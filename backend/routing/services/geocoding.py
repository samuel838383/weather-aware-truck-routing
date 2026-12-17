"""
Geocoding service using Nominatim (OpenStreetMap) with Open-Meteo and Photon fallbacks.
Includes coordinate parsing ("lat, lon") and in-memory caching.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

import hashlib
import requests
from django.core.cache import cache

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
PHOTON_URL = "https://photon.komoot.io/api/"

HEADERS = {
    "User-Agent": "WeatherAwareTruckRouting/1.0 (dispatch-assessment-app)",
    "Accept": "application/json",
}

COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


class GeocodingError(Exception):
    pass


def parse_coordinates(query: str) -> tuple[float, float] | None:
    match = COORD_RE.match(query or "")
    if not match:
        return None
    lat = float(match.group(1))
    lon = float(match.group(2))
    if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
        return (lat, lon)
    return None


def search_locations(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search places matching `query`, returning normalized location dicts."""
    q = (query or "").strip()
    if len(q) < 2:
        return []

    coords = parse_coordinates(q)
    if coords is not None:
        lat, lon = coords
        return [
            {
                "name": f"{lat:.4f}, {lon:.4f}",
                "display_name": f"Coordinates ({lat:.4f}, {lon:.4f})",
                "lat": lat,
                "lon": lon,
                "country": "",
                "admin1": "",
            }
        ]

    q_hash = hashlib.sha256(q.lower().encode("utf-8")).hexdigest()[:16]
    cache_key = f"geocode:v1:{q_hash}:{limit}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    results = _search_nominatim(q, limit)
    if not results:
        results = _search_photon(q, limit)
    if not results:
        results = _search_open_meteo(q, limit)

    if results:
        cache.set(cache_key, results, timeout=3600)
    return results


def resolve_location(value: str | dict[str, Any]) -> dict[str, Any]:
    """
    Resolve either a {lat, lon, label?} dict or a text place query into a single location.
    Raises GeocodingError if not found.
    """
    if isinstance(value, dict):
        if "lat" in value and "lon" in value:
            lat = float(value["lat"])
            lon = float(value["lon"])
            label = str(value.get("display_name") or value.get("name") or f"{lat:.4f}, {lon:.4f}")
            return {"name": label, "display_name": label, "lat": lat, "lon": lon}
        if "query" in value:
            value = str(value["query"])
        else:
            raise GeocodingError("Location object must contain lat/lon or query.")

    q = str(value or "").strip()
    if not q:
        raise GeocodingError("Location cannot be empty.")

    matches = search_locations(q, limit=1)
    if not matches:
        raise GeocodingError(f"Could not find location: '{q}'. Try 'City, State' or coordinates.")
    return matches[0]


def _search_nominatim(q: str, limit: int) -> list[dict[str, Any]]:
    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={
                "q": q,
                "format": "jsonv2",
                "addressdetails": 1,
                "limit": limit,
            },
            headers=HEADERS,
            timeout=6,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        out = []
        for item in data:
            addr = item.get("address", {})
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("village")
                or addr.get("county")
                or item.get("name")
                or q
            )
            state = addr.get("state", "")
            country = addr.get("country_code", "").upper()
            short = f"{city}, {state}" if state else item.get("display_name", city)
            out.append(
                {
                    "name": short,
                    "display_name": item.get("display_name", short),
                    "lat": round(float(item["lat"]), 5),
                    "lon": round(float(item["lon"]), 5),
                    "country": country,
                    "admin1": state,
                }
            )
        return out
    except Exception:
        return []


def _search_photon(q: str, limit: int) -> list[dict[str, Any]]:
    try:
        resp = requests.get(
            PHOTON_URL,
            params={"q": q, "limit": limit, "lang": "en"},
            headers=HEADERS,
            timeout=6,
        )
        if resp.status_code != 200:
            return []
        features = resp.json().get("features", [])
        out = []
        for feat in features:
            props = feat.get("properties", {})
            coords = feat.get("geometry", {}).get("coordinates", [])
            if len(coords) < 2:
                continue
            name = props.get("name") or props.get("city") or q
            state = props.get("state", "")
            country = props.get("country", "")
            parts = [p for p in (name, state, country) if p]
            out.append(
                {
                    "name": f"{name}, {state}" if state and state != name else name,
                    "display_name": ", ".join(parts),
                    "lat": round(float(coords[1]), 5),
                    "lon": round(float(coords[0]), 5),
                    "country": country,
                    "admin1": state,
                }
            )
        return out
    except Exception:
        return []


def _search_open_meteo(q: str, limit: int) -> list[dict[str, Any]]:
    try:
        # Open-Meteo works best on city names without ", ST"
        clean_q = q.split(",")[0].strip()
        resp = requests.get(
            OPEN_METEO_GEOCODE_URL,
            params={"name": clean_q, "count": limit, "language": "en", "format": "json"},
            headers=HEADERS,
            timeout=6,
        )
        if resp.status_code != 200:
            return []
        results = resp.json().get("results", [])
        out = []
        for item in results:
            name = item.get("name", clean_q)
            admin1 = item.get("admin1", "")
            country = item.get("country_code", "")
            parts = [p for p in (name, admin1, country) if p]
            out.append(
                {
                    "name": f"{name}, {admin1}" if admin1 else name,
                    "display_name": ", ".join(parts),
                    "lat": round(float(item["latitude"]), 5),
                    "lon": round(float(item["longitude"]), 5),
                    "country": country,
                    "admin1": admin1,
                }
            )
        return out
    except Exception:
        return []
