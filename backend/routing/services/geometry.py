"""
Geospatial utilities: Haversine distance, route checkpoint sampling at 10/25/50 miles,
step-aware ETA interpolation, route deduplication, and corridor heatmap grid generation.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two (lat, lon) points in statute miles."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(a)))


def _build_cumulative_distances(coords: list[tuple[float, float]]) -> list[float]:
    if not coords:
        return []
    cum = [0.0]
    for i in range(1, len(coords)):
        d = haversine_miles(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1])
        cum.append(cum[-1] + d)
    return cum


def _interpolate_point_at_distance(
    coords: list[tuple[float, float]],
    cum_miles: list[float],
    target_mile: float,
) -> tuple[float, float]:
    """Interpolate (lat, lon) along polyline at a given scaled cumulative milepost."""
    if not coords:
        raise ValueError("Empty route coordinates")
    if target_mile <= 0.0 or len(coords) == 1:
        return coords[0]
    if target_mile >= cum_miles[-1]:
        return coords[-1]

    # Binary search for segment containing target_mile
    lo, hi = 0, len(cum_miles) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if cum_miles[mid] <= target_mile:
            lo = mid
        else:
            hi = mid

    seg_start = cum_miles[lo]
    seg_end = cum_miles[hi]
    seg_len = seg_end - seg_start
    if seg_len <= 1e-9:
        return coords[lo]
    t = (target_mile - seg_start) / seg_len
    lat = coords[lo][0] + t * (coords[hi][0] - coords[lo][0])
    lon = coords[lo][1] + t * (coords[hi][1] - coords[lo][1])
    return (lat, lon)


def _build_step_eta_lookup(
    steps: list[dict[str, Any]] | None,
    total_distance_miles: float,
    total_duration_seconds: float,
) -> tuple[list[float], list[float]]:
    """
    Build monotonic (mile, elapsed_seconds) table from routing steps for realistic ETAs.
    Falls back to linear overall duration if step data is absent or mismatched.
    """
    if not steps or total_distance_miles <= 0:
        return [0.0, max(total_distance_miles, 0.0)], [0.0, max(total_duration_seconds, 0.0)]

    step_miles = [0.0]
    step_secs = [0.0]
    raw_dist_miles = 0.0
    raw_secs = 0.0
    for step in steps:
        raw_dist_miles += float(step.get("distance", 0.0)) / METERS_PER_MILE
        raw_secs += float(step.get("duration", 0.0))
        step_miles.append(raw_dist_miles)
        step_secs.append(raw_secs)

    if raw_dist_miles <= 0.1 or raw_secs <= 0.1:
        return [0.0, total_distance_miles], [0.0, total_duration_seconds]

    dist_scale = total_distance_miles / raw_dist_miles
    time_scale = total_duration_seconds / raw_secs
    return (
        [m * dist_scale for m in step_miles],
        [s * time_scale for s in step_secs],
    )


def _lookup_elapsed_seconds(
    mile_table: list[float],
    sec_table: list[float],
    target_mile: float,
) -> float:
    if target_mile <= 0.0:
        return 0.0
    if target_mile >= mile_table[-1]:
        return sec_table[-1]
    lo, hi = 0, len(mile_table) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if mile_table[mid] <= target_mile:
            lo = mid
        else:
            hi = mid
    span = mile_table[hi] - mile_table[lo]
    if span <= 1e-9:
        return sec_table[lo]
    t = (target_mile - mile_table[lo]) / span
    return sec_table[lo] + t * (sec_table[hi] - sec_table[lo])


def sample_route_checkpoints(
    coords_lat_lon: list[tuple[float, float]],
    total_distance_miles: float,
    total_duration_seconds: float,
    departure_dt: datetime,
    interval_miles: int,
    steps: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Sample checkpoints along the route every `interval_miles` (10, 25, or 50),
    computing exact coordinate, ETA, and Voronoi segment mileage summing to total_distance_miles.
    """
    if not coords_lat_lon:
        return []

    raw_cum = _build_cumulative_distances(coords_lat_lon)
    raw_total = raw_cum[-1]
    if total_distance_miles <= 0:
        total_distance_miles = raw_total
    scale = (total_distance_miles / raw_total) if raw_total > 1e-6 else 1.0
    scaled_cum = [d * scale for d in raw_cum]

    # Generate mileposts: 0, interval, 2*interval, ..., and destination
    mileposts: list[float] = [0.0]
    next_mile = float(interval_miles)
    while next_mile < total_distance_miles - 0.25:
        mileposts.append(next_mile)
        next_mile += float(interval_miles)
    if total_distance_miles > 0.25:
        mileposts.append(total_distance_miles)

    # Compute Voronoi segment lengths so sum(segment_miles) == total_distance_miles
    segment_miles_list: list[float] = []
    n = len(mileposts)
    for i in range(n):
        if n == 1:
            segment_miles_list.append(total_distance_miles)
        elif i == 0:
            segment_miles_list.append((mileposts[0] + mileposts[1]) / 2.0)
        elif i == n - 1:
            segment_miles_list.append(total_distance_miles - (mileposts[i - 1] + mileposts[i]) / 2.0)
        else:
            left_mid = (mileposts[i - 1] + mileposts[i]) / 2.0
            right_mid = (mileposts[i] + mileposts[i + 1]) / 2.0
            segment_miles_list.append(right_mid - left_mid)

    mile_table, sec_table = _build_step_eta_lookup(steps, total_distance_miles, total_duration_seconds)

    checkpoints: list[dict[str, Any]] = []
    for idx, mile in enumerate(mileposts):
        lat, lon = _interpolate_point_at_distance(coords_lat_lon, scaled_cum, mile)
        elapsed_secs = _lookup_elapsed_seconds(mile_table, sec_table, mile)
        eta_dt = departure_dt + timedelta(seconds=elapsed_secs)
        checkpoints.append(
            {
                "index": idx,
                "mile": round(mile, 1),
                "segment_miles": round(segment_miles_list[idx], 2),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "elapsed_minutes": round(elapsed_secs / 60.0, 1),
                "eta_iso": eta_dt.isoformat(),
                "is_origin": idx == 0,
                "is_destination": idx == n - 1 and n > 1,
            }
        )

    return checkpoints


def route_similarity_ratio(
    coords_a: list[tuple[float, float]],
    coords_b: list[tuple[float, float]],
    samples: int = 16,
) -> float:
    """
    Estimate how similar two routes are (0.0 = completely distinct, 1.0 = nearly identical)
    by comparing average minimum distance between sampled points relative to route length.
    """
    if not coords_a or not coords_b:
        return 0.0
    cum_a = _build_cumulative_distances(coords_a)
    cum_b = _build_cumulative_distances(coords_b)
    len_a = cum_a[-1]
    len_b = cum_b[-1]
    if len_a < 1.0 or len_b < 1.0:
        return 1.0

    pts_a = [_interpolate_point_at_distance(coords_a, cum_a, len_a * i / samples) for i in range(1, samples)]
    pts_b = [_interpolate_point_at_distance(coords_b, cum_b, len_b * i / samples) for i in range(1, samples)]

    avg_min_dist = 0.0
    for pa in pts_a:
        min_d = min(haversine_miles(pa[0], pa[1], pb[0], pb[1]) for pb in pts_b)
        avg_min_dist += min_d
    avg_min_dist /= max(len(pts_a), 1)

    # If average separation is < 1.5% of route length (or < 2 miles), treat as nearly identical
    threshold_miles = max(2.0, min(len_a, len_b) * 0.025)
    return max(0.0, min(1.0, 1.0 - (avg_min_dist / (threshold_miles * 2.0))))


def compute_perpendicular_waypoint(
    origin: tuple[float, float],
    destination: tuple[float, float],
    fraction_along: float = 0.5,
    offset_ratio: float = 0.14,
) -> tuple[float, float]:
    """
    Compute an off-axis waypoint perpendicular to the origin-destination line
    for generating genuinely distinct alternative road routes.
    """
    lat1, lon1 = origin
    lat2, lon2 = destination

    mid_lat = lat1 + fraction_along * (lat2 - lat1)
    mid_lon = lon1 + fraction_along * (lon2 - lon1)

    cos_lat = max(0.2, math.cos(math.radians(mid_lat)))
    dx = (lon2 - lon1) * cos_lat
    dy = lat2 - lat1

    # Perpendicular vector (-dy, dx)
    perp_lat = -dy
    perp_lon = dx / cos_lat

    new_lat = max(-85.0, min(85.0, mid_lat + offset_ratio * perp_lat))
    new_lon = ((mid_lon + offset_ratio * perp_lon + 180.0) % 360.0) - 180.0
    return (round(new_lat, 5), round(new_lon, 5))


def simplify_polyline(
    coords: list[tuple[float, float]],
    max_points: int = 450,
) -> list[list[float]]:
    """
    Downsample dense polyline for smooth frontend GeoJSON rendering while preserving shape.
    Returns GeoJSON [lon, lat] coordinate pairs.
    """
    if not coords:
        return []
    if len(coords) <= max_points:
        return [[round(lon, 5), round(lat, 5)] for lat, lon in coords]
    step = (len(coords) - 1) / (max_points - 1)
    result = []
    for i in range(max_points - 1):
        lat, lon = coords[int(round(i * step))]
        result.append([round(lon, 5), round(lat, 5)])
    lat_last, lon_last = coords[-1]
    result.append([round(lon_last, 5), round(lat_last, 5)])
    return result


def generate_corridor_grid(
    routes_coords: list[list[tuple[float, float]]],
    max_points: int = 72,
) -> list[tuple[float, float]]:
    """
    Generate a well-distributed spatial grid hugging the 3 route corridors for the
    0-48h weather heatmap. Avoids wasting points in empty corners of bounding boxes.
    """
    if not routes_coords:
        return []

    # Estimate overall route span to choose sensible corridor buffer & dedup radius
    first_route = routes_coords[0]
    span_miles = haversine_miles(
        first_route[0][0], first_route[0][1], first_route[-1][0], first_route[-1][1]
    )
    corridor_half_width_miles = max(12.0, min(55.0, span_miles * 0.08))
    dedup_radius_miles = max(8.0, span_miles / 18.0)

    candidates: list[tuple[float, float]] = []
    steps_per_route = 14

    for coords in routes_coords:
        if len(coords) < 2:
            continue
        cum = _build_cumulative_distances(coords)
        total = cum[-1]
        if total <= 0:
            continue

        for i in range(steps_per_route + 1):
            d = total * (i / steps_per_route)
            lat, lon = _interpolate_point_at_distance(coords, cum, d)
            candidates.append((lat, lon))

            # Bearing approximation for lateral flank points
            d_next = min(total, d + max(1.0, total * 0.02))
            d_prev = max(0.0, d - max(1.0, total * 0.02))
            p1 = _interpolate_point_at_distance(coords, cum, d_prev)
            p2 = _interpolate_point_at_distance(coords, cum, d_next)
            dlat = p2[0] - p1[0]
            dlon = (p2[1] - p1[1]) * max(0.2, math.cos(math.radians(lat)))
            mag = math.hypot(dlat, dlon)
            if mag > 1e-6:
                # 1 degree latitude ~ 69.0 miles
                offset_deg = corridor_half_width_miles / 69.0
                nx = -dlat / mag
                ny = dlon / mag
                cos_l = max(0.2, math.cos(math.radians(lat)))
                candidates.append((lat + offset_deg * ny, lon + (offset_deg * nx) / cos_l))
                candidates.append((lat - offset_deg * ny, lon - (offset_deg * nx) / cos_l))

    # Spatial deduplication so points are evenly spaced and capped at max_points
    selected: list[tuple[float, float]] = []
    # Iteratively relax dedup radius if needed, or tighten if too many
    radius = dedup_radius_miles
    for _ in range(4):
        selected = []
        for pt in candidates:
            if all(haversine_miles(pt[0], pt[1], s[0], s[1]) >= radius for s in selected):
                selected.append((round(pt[0], 4), round(pt[1], 4)))
                if len(selected) >= max_points:
                    break
        if len(selected) >= min(24, len(candidates)):
            break
        radius *= 0.65

    return selected[:max_points]
