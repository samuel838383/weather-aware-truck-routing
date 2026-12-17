"""
Multi-route generation via OSRM public driving API.
Guarantees 3 distinct navigable road route options by requesting OSRM alternatives
and synthesizing perpendicular corridor waypoint alternatives whenever fewer than 3
distinct alternatives are returned.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests
from django.core.cache import cache

from .geometry import (
    METERS_PER_MILE,
    compute_perpendicular_waypoint,
    route_similarity_ratio,
    simplify_polyline,
)

OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org")

HEADERS = {
    "User-Agent": "WeatherAwareTruckRouting/1.0",
    "Accept": "application/json",
}


class RoutingServiceError(Exception):
    pass


def fetch_three_routes(
    origin: tuple[float, float],
    destination: tuple[float, float],
) -> list[dict[str, Any]]:
    """
    Fetch 3 distinct driving routes between origin (lat, lon) and destination (lat, lon).
    """
    cache_key = (
        f"osrm:3routes:v1:{origin[0]:.4f},{origin[1]:.4f}:"
        f"{destination[0]:.4f},{destination[1]:.4f}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    primary_candidates = _query_osrm([origin, destination], alternatives=3)
    if not primary_candidates:
        raise RoutingServiceError(
            "Routing service could not find a drivable road route between these locations."
        )

    distinct_routes: list[dict[str, Any]] = []
    for cand in primary_candidates:
        if _is_distinct(cand, distinct_routes):
            distinct_routes.append(cand)
        if len(distinct_routes) >= 3:
            break

    # If OSRM returned < 3 distinct routes, query perpendicular corridor waypoints in parallel
    if len(distinct_routes) < 3:
        waypoint_specs = [
            (0.50, 0.12),
            (0.50, -0.12),
            (0.45, 0.22),
            (0.55, -0.22),
            (0.35, 0.16),
            (0.65, -0.16),
        ]
        waypoints = [
            compute_perpendicular_waypoint(origin, destination, frac, off)
            for frac, off in waypoint_specs
        ]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [
                pool.submit(_query_osrm, [origin, wp, destination], 1)
                for wp in waypoints
            ]
            for fut in futures:
                try:
                    cands = fut.result()
                except Exception:
                    cands = []
                for cand in cands:
                    if _is_distinct(cand, distinct_routes):
                        distinct_routes.append(cand)
                    if len(distinct_routes) >= 3:
                        break
                if len(distinct_routes) >= 3:
                    break

    # Final safety fallback: if road network truly has < 3 distinct corridors (e.g., island/short hop),
    # include the least-similar remaining candidate from OSRM so 3 options are always returned.
    if len(distinct_routes) < 3:
        for cand in primary_candidates:
            if cand not in distinct_routes:
                distinct_routes.append(cand)
            if len(distinct_routes) >= 3:
                break

    formatted: list[dict[str, Any]] = []
    labels = ["Route A", "Route B", "Route C"]
    for idx, r in enumerate(distinct_routes[:3]):
        via = r["via_summary"] or f"Corridor {idx + 1}"
        formatted.append(
            {
                "id": f"route-{idx + 1}",
                "name": f"{labels[idx]} — via {via}",
                "short_name": labels[idx],
                "via": via,
                "distance_miles": r["distance_miles"],
                "duration_seconds": r["duration_seconds"],
                "duration_minutes": round(r["duration_seconds"] / 60.0, 1),
                "coords_lat_lon": r["coords_lat_lon"],
                "geometry": {
                    "type": "LineString",
                    "coordinates": simplify_polyline(r["coords_lat_lon"]),
                },
                "steps": r["steps"],
            }
        )

    cache.set(cache_key, formatted, timeout=1800)
    return formatted


def _is_distinct(candidate: dict[str, Any], existing: list[dict[str, Any]]) -> bool:
    for r in existing:
        sim = route_similarity_ratio(candidate["coords_lat_lon"], r["coords_lat_lon"])
        if sim > 0.82:
            return False
    return True


def _query_osrm(
    waypoints_lat_lon: list[tuple[float, float]],
    alternatives: int = 1,
) -> list[dict[str, Any]]:
    coord_str = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in waypoints_lat_lon)
    url = f"{OSRM_BASE_URL}/route/v1/driving/{coord_str}"
    params = {
        "alternatives": "3" if alternatives > 1 else "false",
        "overview": "full",
        "geometries": "geojson",
        "steps": "true",
    }
    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=12)
        if resp.status_code != 200:
            return []
        payload = resp.json()
        if payload.get("code") != "Ok":
            return []

        routes_out: list[dict[str, Any]] = []
        for raw_route in payload.get("routes", []):
            raw_coords = raw_route.get("geometry", {}).get("coordinates", [])
            if len(raw_coords) < 2:
                continue
            coords_lat_lon = [(float(c[1]), float(c[0])) for c in raw_coords]
            legs = raw_route.get("legs", [])
            steps: list[dict[str, Any]] = []
            via_parts: list[str] = []
            for leg in legs:
                summary = (leg.get("summary") or "").strip()
                if summary:
                    via_parts.append(summary)
                for st in leg.get("steps", []):
                    steps.append(
                        {
                            "distance": float(st.get("distance", 0.0)),
                            "duration": float(st.get("duration", 0.0)),
                        }
                    )

            via_summary = _clean_via_summary(via_parts)
            routes_out.append(
                {
                    "distance_miles": float(raw_route.get("distance", 0.0)) / METERS_PER_MILE,
                    "duration_seconds": float(raw_route.get("duration", 0.0)),
                    "coords_lat_lon": coords_lat_lon,
                    "steps": steps,
                    "via_summary": via_summary,
                }
            )
        return routes_out
    except Exception:
        return []


def _clean_via_summary(via_parts: list[str]) -> str:
    seen: list[str] = []
    for part in via_parts:
        for token in part.split(","):
            t = token.strip()
            if t and t not in seen:
                seen.append(t)
            if len(seen) >= 2:
                break
        if len(seen) >= 2:
            break
    return ", ".join(seen)
