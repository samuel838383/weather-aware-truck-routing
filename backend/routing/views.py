from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .risk_engine import (
    assess_checkpoint_risk,
    rank_and_recommend_routes,
    summarize_route_risk,
)
from .serializers import AnalyzeRouteRequestSerializer
from .services.geocoding import GeocodingError, resolve_location, search_locations
from .services.geometry import (
    generate_corridor_grid,
    haversine_miles,
    sample_route_checkpoints,
)
from .services.routing import RoutingServiceError, fetch_three_routes
from .services.weather import (
    WeatherServiceError,
    apply_stress_test_overlay,
    build_heatmap_frames,
    fetch_weather_series_map,
    sample_weather_at_time,
)


@api_view(["GET"])
def health_check(request):
    return Response({"status": "ok", "service": "weather-aware-truck-routing"})


@api_view(["GET"])
def geocode_places(request):
    q = request.query_params.get("q", "").strip()
    try:
        limit = min(10, max(1, int(request.query_params.get("limit", 5))))
    except ValueError:
        limit = 5

    if len(q) < 2:
        return Response({"results": []})

    results = search_locations(q, limit=limit)
    return Response({"results": results})


@api_view(["POST"])
def analyze_routes(request):
    serializer = AnalyzeRouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(
            {"error": "Invalid request parameters.", "details": serializer.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = serializer.validated_data
    departure_dt: datetime = data["departure_time"]
    if departure_dt.tzinfo is None:
        departure_dt = departure_dt.replace(tzinfo=timezone.utc)
    else:
        departure_dt = departure_dt.astimezone(timezone.utc)

    load_weight_lbs = float(data["load_weight_lbs"])
    interval_miles = int(data["sample_interval_miles"])
    scenario = data.get("scenario", "live")

    # 1. Resolve origin & destination
    try:
        origin_loc = resolve_location(data["origin"])
        dest_loc = resolve_location(data["destination"])
    except GeocodingError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    origin_pt = (origin_loc["lat"], origin_loc["lon"])
    dest_pt = (dest_loc["lat"], dest_loc["lon"])
    corridor_span_miles = haversine_miles(origin_pt[0], origin_pt[1], dest_pt[0], dest_pt[1])
    if corridor_span_miles < 1.0:
        return Response(
            {"error": "Origin and destination must be at least 1 mile apart."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # 2. Generate 3 distinct routes via OSRM
    try:
        raw_routes = fetch_three_routes(origin_pt, dest_pt)
    except RoutingServiceError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

    # 3. Sample checkpoints every 10 / 25 / 50 miles with truck ETA at each checkpoint
    max_eta_dt = departure_dt + timedelta(hours=48)
    all_checkpoint_coords: list[tuple[float, float]] = []
    routes_with_checkpoints: list[dict[str, Any]] = []

    for r in raw_routes:
        checkpoints = sample_route_checkpoints(
            coords_lat_lon=r["coords_lat_lon"],
            total_distance_miles=r["distance_miles"],
            total_duration_seconds=r["duration_seconds"],
            departure_dt=departure_dt,
            interval_miles=interval_miles,
            steps=r["steps"],
        )
        for cp in checkpoints:
            all_checkpoint_coords.append((cp["lat"], cp["lon"]))
            cp_dt = datetime.fromisoformat(cp["eta_iso"])
            if cp_dt > max_eta_dt:
                max_eta_dt = cp_dt
        routes_with_checkpoints.append((r, checkpoints))

    now_utc = datetime.now(timezone.utc)
    days_ahead = max(3, min(16, int((max_eta_dt - now_utc).total_seconds() / 86400.0 + 2)))
    corridor_center = (
        (origin_pt[0] + dest_pt[0]) / 2.0,
        (origin_pt[1] + dest_pt[1]) / 2.0,
    )
    all_routes_coords = [r["coords_lat_lon"] for r in raw_routes]

    # 4. Fetch checkpoint + corridor heatmap weather in one deduplicated batch call
    heatmap_grid = generate_corridor_grid(all_routes_coords, max_points=64)
    combined_coords = all_checkpoint_coords + heatmap_grid
    try:
        combined_series_map = fetch_weather_series_map(combined_coords, days_ahead)
        cp_series_map = combined_series_map
        heatmap_payload = build_heatmap_frames(
            all_routes_coords,
            departure_dt,
            load_weight_lbs,
            days_ahead,
            corridor_center,
            corridor_span_miles,
            scenario,
            prefetched_series_map=combined_series_map,
            grid_points_override=heatmap_grid,
        )
    except WeatherServiceError as exc:
        return Response({"error": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)

    # 5. Evaluate checkpoint weather + load-adjusted risk + summarize each route
    analyzed_routes: list[dict[str, Any]] = []
    for r, checkpoints in routes_with_checkpoints:
        enriched_checkpoints: list[dict[str, Any]] = []
        for cp in checkpoints:
            eta_dt = datetime.fromisoformat(cp["eta_iso"])
            series = cp_series_map[(cp["lat"], cp["lon"])]
            weather = sample_weather_at_time(series, eta_dt)
            if scenario != "live":
                weather = apply_stress_test_overlay(
                    weather,
                    cp["lat"],
                    cp["lon"],
                    eta_dt,
                    departure_dt,
                    corridor_center,
                    corridor_span_miles,
                    scenario,
                )

            risk = assess_checkpoint_risk(
                wind_mph=weather["wind_mph"],
                rain_in_hr=weather["rain_in_hr"],
                snow_in_hr=weather["snow_in_hr"],
                load_weight_lbs=load_weight_lbs,
            )
            enriched_checkpoints.append(
                {
                    **cp,
                    "weather": weather,
                    "risk": risk.to_dict(),
                }
            )

        summary = summarize_route_risk(
            checkpoints=enriched_checkpoints,
            total_distance_miles=r["distance_miles"],
            duration_minutes=r["duration_minutes"],
        )

        analyzed_routes.append(
            {
                "id": r["id"],
                "name": r["name"],
                "short_name": r["short_name"],
                "via": r["via"],
                "geometry": r["geometry"],
                "summary": summary,
                "checkpoints": enriched_checkpoints,
            }
        )

    # 6. Rank and recommend best route
    ranked_routes = rank_and_recommend_routes(analyzed_routes)

    return Response(
        {
            "origin": origin_loc,
            "destination": dest_loc,
            "departure_time": departure_dt.isoformat(),
            "load_weight_lbs": load_weight_lbs,
            "sample_interval_miles": interval_miles,
            "scenario": scenario,
            "routes": ranked_routes,
            "heatmap": heatmap_payload,
        }
    )
