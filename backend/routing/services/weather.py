"""
Weather forecast service powered by Open-Meteo.
Fetches hourly wind, rain, snowfall, temperature, and visibility in batches,
normalizes units dynamically (mph, in/hr), caches grid tiles, and builds both
checkpoint ETA weather lookups and 0-48h corridor heatmap frames.
"""

from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from django.core.cache import cache

from ..risk_engine import assess_checkpoint_risk
from .geometry import generate_corridor_grid, haversine_miles

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
BATCH_SIZE = 90
HEADERS = {
    "User-Agent": "WeatherAwareTruckRouting/1.0",
    "Accept": "application/json",
}


class WeatherServiceError(Exception):
    pass


def _grid_key(lat: float, lon: float) -> tuple[float, float]:
    """Snap coordinates to 0.2 deg (~14 mile) grid matching NWP model resolution and avoiding 429s."""
    return (round(round(lat / 0.2) * 0.2, 1), round(round(lon / 0.2) * 0.2, 1))


def _parse_utc_hour_timestamps(time_list: list[str]) -> list[datetime]:
    parsed: list[datetime] = []
    for ts in time_list:
        # Open-Meteo returns ISO strings like '2026-12-17T13:00'
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        parsed.append(dt)
    return parsed


def _unit_multiplier(unit_str: str | None, target: str) -> float:
    u = (unit_str or "").lower().strip()
    if target == "mph":
        if "km" in u:
            return 0.621371
        if "m/s" in u:
            return 2.23694
        if "kn" in u:
            return 1.15078
        return 1.0
    if target == "inch":
        if u == "cm":
            return 1.0 / 2.54
        if u == "mm":
            return 1.0 / 25.4
        return 1.0
    if target == "fahrenheit":
        return 1.0
    return 1.0


def _fetch_open_meteo_batch(
    coords: list[tuple[float, float]],
    forecast_days: int,
) -> dict[tuple[float, float], dict[str, Any]]:
    if not coords:
        return {}

    lats = ",".join(f"{lat:.4f}" for lat, _ in coords)
    lons = ",".join(f"{lon:.4f}" for _, lon in coords)

    resp = None
    for attempt in range(3):
        try:
            resp = requests.get(
                OPEN_METEO_FORECAST_URL,
                params={
                    "latitude": lats,
                    "longitude": lons,
                    "hourly": "wind_speed_10m,wind_gusts_10m,rain,snowfall,temperature_2m,weather_code,visibility",
                    "wind_speed_unit": "mph",
                    "precipitation_unit": "inch",
                    "temperature_unit": "fahrenheit",
                    "timezone": "UTC",
                    "forecast_days": max(3, min(16, forecast_days)),
                },
                headers=HEADERS,
                timeout=15,
            )
        except requests.RequestException as exc:
            if attempt == 2:
                raise WeatherServiceError(f"Unable to reach Open-Meteo weather service: {exc}") from exc
            time.sleep(1.0 * (attempt + 1))
            continue

        if resp.status_code in (429, 502, 503, 504) and attempt < 2:
            time.sleep(1.5 * (attempt + 1))
            continue
        break

    if resp is None or resp.status_code != 200:
        code = resp.status_code if resp is not None else "unknown"
        raise WeatherServiceError(f"Open-Meteo API returned HTTP {code}")

    raw = resp.json()
    items = raw if isinstance(raw, list) else [raw]

    result: dict[tuple[float, float], dict[str, Any]] = {}
    for coord, item in zip(coords, items):
        hourly = item.get("hourly", {})
        units = item.get("hourly_units", {})
        times = _parse_utc_hour_timestamps(hourly.get("time", []))

        wind_mult = _unit_multiplier(units.get("wind_speed_10m"), "mph")
        gust_mult = _unit_multiplier(units.get("wind_gusts_10m"), "mph")
        rain_mult = _unit_multiplier(units.get("rain"), "inch")
        snow_mult = _unit_multiplier(units.get("snowfall"), "inch")

        vis_raw = hourly.get("visibility", [])
        vis_unit = (units.get("visibility") or "m").lower()
        vis_mult = 0.000621371 if vis_unit == "m" else (0.621371 if "km" in vis_unit else 1.0)

        series = {
            "times": times,
            "wind_mph": [float(v or 0.0) * wind_mult for v in hourly.get("wind_speed_10m", [])],
            "gusts_mph": [float(v or 0.0) * gust_mult for v in hourly.get("wind_gusts_10m", [])],
            "rain_in_hr": [float(v or 0.0) * rain_mult for v in hourly.get("rain", [])],
            "snow_in_hr": [float(v or 0.0) * snow_mult for v in hourly.get("snowfall", [])],
            "temp_f": [float(v if v is not None else 50.0) for v in hourly.get("temperature_2m", [])],
            "weather_code": [int(v if v is not None else 0) for v in hourly.get("weather_code", [])],
            "visibility_miles": [
                round(float(v if v is not None else 16093.0) * vis_mult, 1) for v in vis_raw
            ],
        }
        result[coord] = series
    return result


def fetch_weather_series_map(
    points: list[tuple[float, float]],
    forecast_days: int = 4,
) -> dict[tuple[float, float], dict[str, Any]]:
    """
    Fetch (with caching & batching) hourly weather series for any set of (lat, lon) points.
    Returns a map keyed by exact input (lat, lon) -> hourly series dict.
    """
    unique_snapped: dict[tuple[float, float], tuple[float, float]] = {}
    point_to_snapped: dict[tuple[float, float], tuple[float, float]] = {}
    for lat, lon in points:
        snapped = _grid_key(lat, lon)
        point_to_snapped[(lat, lon)] = snapped
        unique_snapped[snapped] = snapped

    series_by_snapped: dict[tuple[float, float], dict[str, Any]] = {}
    missing: list[tuple[float, float]] = []

    for snapped in unique_snapped:
        cache_key = f"om:hourly:v2:{snapped[0]:.1f},{snapped[1]:.1f}:d{forecast_days}"
        cached = cache.get(cache_key)
        if cached is not None:
            series_by_snapped[snapped] = cached
        else:
            missing.append(snapped)

    if missing:
        batches = [missing[i : i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(_fetch_open_meteo_batch, b, forecast_days) for b in batches]
            for fut in futures:
                batch_res = fut.result()
                for snapped, series in batch_res.items():
                    series_by_snapped[snapped] = series
                    cache_key = f"om:hourly:v2:{snapped[0]:.1f},{snapped[1]:.1f}:d{forecast_days}"
                    cache.set(cache_key, series, timeout=900)

    return {pt: series_by_snapped[snapped] for pt, snapped in point_to_snapped.items()}


def sample_weather_at_time(
    series: dict[str, Any],
    target_dt: datetime,
) -> dict[str, Any]:
    """Interpolate hourly weather series at `target_dt` (UTC)."""
    times: list[datetime] = series["times"]
    if not times:
        return {
            "wind_mph": 0.0,
            "wind_gusts_mph": 0.0,
            "rain_in_hr": 0.0,
            "snow_in_hr": 0.0,
            "temp_f": 55.0,
            "visibility_miles": 10.0,
            "weather_code": 0,
            "condition": "Clear",
            "forecast_note": None,
        }

    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=timezone.utc)
    else:
        target_dt = target_dt.astimezone(timezone.utc)

    forecast_note = None
    if target_dt <= times[0]:
        idx0, idx1, frac = 0, 0, 0.0
        if (times[0] - target_dt).total_seconds() > 7200:
            forecast_note = "Historical departure clamped to earliest available forecast hour."
    elif target_dt >= times[-1]:
        idx0, idx1, frac = len(times) - 1, len(times) - 1, 0.0
        if (target_dt - times[-1]).total_seconds() > 7200:
            forecast_note = "ETA beyond 16-day forecast horizon; clamped to latest forecast hour."
    else:
        lo, hi = 0, len(times) - 1
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if times[mid] <= target_dt:
                lo = mid
            else:
                hi = mid
        idx0, idx1 = lo, hi
        span = (times[idx1] - times[idx0]).total_seconds()
        frac = ((target_dt - times[idx0]).total_seconds() / span) if span > 0 else 0.0

    def lerp(arr: list[float], default: float = 0.0) -> float:
        if not arr:
            return default
        v0 = arr[min(idx0, len(arr) - 1)]
        v1 = arr[min(idx1, len(arr) - 1)]
        return v0 + frac * (v1 - v0)

    wind = round(max(0.0, lerp(series["wind_mph"])), 1)
    gusts = round(max(wind, lerp(series["gusts_mph"])), 1)
    rain = round(max(0.0, lerp(series["rain_in_hr"])), 2)
    snow = round(max(0.0, lerp(series["snow_in_hr"])), 2)
    temp = round(lerp(series["temp_f"], 55.0), 1)
    vis = round(max(0.1, lerp(series["visibility_miles"], 10.0)), 1)
    code_arr = series["weather_code"]
    w_code = code_arr[min(idx0 if frac < 0.5 else idx1, len(code_arr) - 1)] if code_arr else 0

    return {
        "wind_mph": wind,
        "wind_gusts_mph": gusts,
        "rain_in_hr": rain,
        "snow_in_hr": snow,
        "temp_f": temp,
        "visibility_miles": vis,
        "weather_code": w_code,
        "condition": _describe_weather(w_code, wind, rain, snow),
        "forecast_note": forecast_note,
    }


def apply_stress_test_overlay(
    weather: dict[str, Any],
    lat: float,
    lon: float,
    eval_dt: datetime,
    departure_dt: datetime,
    corridor_center: tuple[float, float],
    corridor_span_miles: float,
    scenario: str,
) -> dict[str, Any]:
    """
    Optional synthetic storm overlay (`winter_storm` or `high_wind`) that moves across the
    trip corridor over 0-48h. Strictly opt-in for testing Severe/No-Travel/Load rules when
    real-world weather is calm.
    """
    if scenario not in ("winter_storm", "high_wind"):
        return weather

    hours_since_dep = (eval_dt - departure_dt).total_seconds() / 3600.0
    # Storm center drifts gently across the central corridor so it intersects routes and moves over 0-48h
    drift_lat = math.sin(hours_since_dep * 0.18) * 0.35
    drift_lon = math.cos(hours_since_dep * 0.10) * 0.45 - 0.15
    storm_lat = corridor_center[0] + 0.15 + drift_lat
    storm_lon = corridor_center[1] + drift_lon

    dist_miles = haversine_miles(lat, lon, storm_lat, storm_lon)
    radius_miles = max(55.0, min(160.0, corridor_span_miles * 0.25))
    intensity = math.exp(-((dist_miles / radius_miles) ** 2))

    if intensity < 0.08:
        return weather

    out = dict(weather)
    if scenario == "winter_storm":
        add_wind = round(48.0 * intensity, 1)
        add_snow = round(2.6 * intensity, 2)
        out["wind_mph"] = round(max(out["wind_mph"], add_wind), 1)
        out["wind_gusts_mph"] = round(max(out["wind_gusts_mph"], out["wind_mph"] * 1.25), 1)
        out["snow_in_hr"] = round(max(out["snow_in_hr"], add_snow), 2)
        out["temp_f"] = round(min(out["temp_f"], 26.0 - 8.0 * intensity), 1)
        out["condition"] = "Heavy Snow & Gale" if intensity > 0.55 else "Snow Squall"
    elif scenario == "high_wind":
        add_wind = round(52.0 * intensity, 1)
        add_rain = round(0.75 * intensity, 2)
        out["wind_mph"] = round(max(out["wind_mph"], add_wind), 1)
        out["wind_gusts_mph"] = round(max(out["wind_gusts_mph"], out["wind_mph"] * 1.3), 1)
        out["rain_in_hr"] = round(max(out["rain_in_hr"], add_rain), 2)
        out["condition"] = "Severe Crosswinds & Rain" if intensity > 0.55 else "Windy / Rain"

    return out


def build_heatmap_frames(
    routes_coords: list[list[tuple[float, float]]],
    departure_dt: datetime,
    load_weight_lbs: float,
    forecast_days: int,
    corridor_center: tuple[float, float],
    corridor_span_miles: float,
    scenario: str = "live",
    prefetched_series_map: dict[tuple[float, float], dict[str, Any]] | None = None,
    grid_points_override: list[tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """
    Build 49 hourly heatmap frames (0..48h from departure) across the trip corridor.
    Precomputing all 49 frames in one response lets the frontend scrub 0-48h at 60fps.
    """
    grid_points = grid_points_override if grid_points_override is not None else generate_corridor_grid(routes_coords, max_points=64)
    if prefetched_series_map is not None and all(pt in prefetched_series_map for pt in grid_points):
        series_map = prefetched_series_map
    else:
        series_map = fetch_weather_series_map(grid_points, forecast_days=forecast_days)

    dep_utc = departure_dt.astimezone(timezone.utc) if departure_dt.tzinfo else departure_dt.replace(tzinfo=timezone.utc)

    frames: list[dict[str, Any]] = []
    for hour_offset in range(0, 49):
        eval_dt = dep_utc + timedelta(hours=hour_offset)
        points_payload: list[list[Any]] = []
        max_risk_score = 0

        for lat, lon in grid_points:
            w = sample_weather_at_time(series_map[(lat, lon)], eval_dt)
            if scenario != "live":
                w = apply_stress_test_overlay(
                    w, lat, lon, eval_dt, dep_utc, corridor_center, corridor_span_miles, scenario
                )
            risk = assess_checkpoint_risk(
                w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_weight_lbs
            )
            if risk.score > max_risk_score:
                max_risk_score = risk.score

            # Compact array per point for minimal JSON payload & fast MapLibre GeoJSON conversion:
            # [lon, lat, risk_score, wind_mph, rain_in_hr, snow_in_hr, temp_f]
            points_payload.append(
                [
                    round(lon, 4),
                    round(lat, 4),
                    risk.score,
                    w["wind_mph"],
                    w["rain_in_hr"],
                    w["snow_in_hr"],
                    w["temp_f"],
                ]
            )

        frames.append(
            {
                "hour_offset": hour_offset,
                "timestamp_iso": eval_dt.isoformat(),
                "max_risk_score": max_risk_score,
                "points": points_payload,
            }
        )

    return {
        "point_count": len(grid_points),
        "fields": ["lon", "lat", "risk_score", "wind_mph", "rain_in_hr", "snow_in_hr", "temp_f"],
        "frames": frames,
    }


def _describe_weather(code: int, wind_mph: float, rain_in: float, snow_in: float) -> str:
    if snow_in >= 1.0:
        return "Heavy Snow"
    if snow_in >= 0.2:
        return "Snow"
    if rain_in >= 0.5:
        return "Heavy Rain"
    if rain_in >= 0.1:
        return "Rain"
    if wind_mph >= 35:
        return "High Wind"
    if wind_mph >= 25:
        return "Breezy"
    if code in (0, 1):
        return "Clear"
    if code in (2, 3):
        return "Cloudy"
    if code in (45, 48):
        return "Fog"
    if code >= 95:
        return "Thunderstorm"
    return "Fair"
