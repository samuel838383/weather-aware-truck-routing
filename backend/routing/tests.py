from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from routing.risk_engine import (
    RiskLevel,
    assess_checkpoint_risk,
    rank_and_recommend_routes,
    summarize_route_risk,
)
from routing.services.geometry import haversine_miles, sample_route_checkpoints


class RiskEngineThresholdTests(TestCase):
    def test_wind_thresholds_light_load(self):
        self.assertEqual(assess_checkpoint_risk(24.9, 0.0, 0.0, 20000).level, RiskLevel.LOW)
        self.assertEqual(assess_checkpoint_risk(25.0, 0.0, 0.0, 20000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(34.9, 0.0, 0.0, 20000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(35.0, 0.0, 0.0, 20000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(44.9, 0.0, 0.0, 20000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(45.0, 0.0, 0.0, 20000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(54.9, 0.0, 0.0, 20000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(55.0, 0.0, 0.0, 10000).level, RiskLevel.NO_TRAVEL)

    def test_load_weight_escalation_rules(self):
        # 35-44 mph + <=40,000 lb -> High; >40,000 lb -> Severe
        r_under_40k = assess_checkpoint_risk(40.0, 0.0, 0.0, 40000)
        self.assertEqual(r_under_40k.level, RiskLevel.HIGH)
        self.assertFalse(r_under_40k.load_escalated)

        r_over_40k = assess_checkpoint_risk(40.0, 0.0, 0.0, 40001)
        self.assertEqual(r_over_40k.level, RiskLevel.SEVERE)
        self.assertTrue(r_over_40k.load_escalated)

        # 45-54 mph + <=30,000 lb -> Severe; >30,000 lb -> No Travel
        r_under_30k = assess_checkpoint_risk(48.0, 0.0, 0.0, 30000)
        self.assertEqual(r_under_30k.level, RiskLevel.SEVERE)
        self.assertFalse(r_under_30k.load_escalated)

        r_over_30k = assess_checkpoint_risk(48.0, 0.0, 0.0, 30001)
        self.assertEqual(r_over_30k.level, RiskLevel.NO_TRAVEL)
        self.assertTrue(r_over_30k.load_escalated)

    def test_rain_thresholds(self):
        self.assertEqual(assess_checkpoint_risk(5.0, 0.09, 0.0, 25000).level, RiskLevel.LOW)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.10, 0.0, 25000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.25, 0.0, 25000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.26, 0.0, 25000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.50, 0.0, 25000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.51, 0.0, 25000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(5.0, 1.00, 0.0, 25000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(5.0, 1.01, 0.0, 25000).level, RiskLevel.NO_TRAVEL)

    def test_snow_thresholds(self):
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 0.49, 25000).level, RiskLevel.LOW)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 0.50, 25000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 1.00, 25000).level, RiskLevel.MODERATE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 1.01, 25000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 2.00, 25000).level, RiskLevel.HIGH)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 2.01, 25000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 3.00, 25000).level, RiskLevel.SEVERE)
        self.assertEqual(assess_checkpoint_risk(5.0, 0.0, 3.01, 25000).level, RiskLevel.NO_TRAVEL)


class RouteRecommendationTests(TestCase):
    def _make_route(self, rid, no_travel, severe, high, avg_risk, duration):
        return {
            "id": rid,
            "summary": {
                "no_travel_miles": no_travel,
                "severe_miles": severe,
                "high_miles": high,
                "average_risk": avg_risk,
                "duration_minutes": duration,
                "distance_miles": 200.0,
            },
        }

    def test_recommendation_priority_order(self):
        routes = [
            self._make_route("fast-but-severe", 0, 25, 0, 0.5, 180),
            self._make_route("no-severe-high-avg", 0, 0, 10, 0.9, 240),
            self._make_route("best-low-high", 0, 0, 5, 1.2, 260),
        ]
        ranked = rank_and_recommend_routes(routes)
        self.assertEqual([r["id"] for r in ranked], ["best-low-high", "no-severe-high-avg", "fast-but-severe"])
        self.assertTrue(ranked[0]["is_recommended"])
        self.assertEqual(ranked[0]["rank"], 1)

    def test_tie_breakers_avg_risk_then_duration(self):
        routes = [
            self._make_route("slower-equal-risk", 0, 0, 0, 0.25, 300),
            self._make_route("faster-equal-risk", 0, 0, 0, 0.25, 250),
            self._make_route("higher-avg-risk", 0, 0, 0, 0.60, 200),
        ]
        ranked = rank_and_recommend_routes(routes)
        self.assertEqual([r["id"] for r in ranked], ["faster-equal-risk", "slower-equal-risk", "higher-avg-risk"])


class GeometrySamplingTests(TestCase):
    def test_checkpoint_sampling_intervals_and_etas(self):
        dep = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        # Roughly ~110 miles straight north-south along -87.62
        coords = [(41.0, -87.62), (42.6, -87.62)]
        total_miles = haversine_miles(41.0, -87.62, 42.6, -87.62)
        duration_secs = 7200.0  # 2 hours

        for interval in (10, 25, 50):
            cps = sample_route_checkpoints(
                coords_lat_lon=coords,
                total_distance_miles=total_miles,
                total_duration_seconds=duration_secs,
                departure_dt=dep,
                interval_miles=interval,
            )
            self.assertGreaterEqual(len(cps), 3)
            self.assertEqual(cps[0]["mile"], 0.0)
            self.assertAlmostEqual(cps[-1]["mile"], round(total_miles, 1), places=1)
            self.assertAlmostEqual(
                sum(c["segment_miles"] for c in cps),
                total_miles,
                places=1,
            )
            etas = [datetime.fromisoformat(c["eta_iso"]) for c in cps]
            self.assertEqual(etas[0], dep)
            self.assertEqual(etas[-1], dep + timedelta(seconds=duration_secs))
            self.assertTrue(all(etas[i] < etas[i + 1] for i in range(len(etas) - 1)))

    def test_summarize_route_risk_totals(self):
        cps = [
            {
                "segment_miles": 25.0,
                "weather": {"wind_mph": 10.0, "rain_in_hr": 0.0, "snow_in_hr": 0.0},
                "risk": assess_checkpoint_risk(10.0, 0.0, 0.0, 35000).to_dict(),
            },
            {
                "segment_miles": 25.0,
                "weather": {"wind_mph": 48.0, "rain_in_hr": 0.0, "snow_in_hr": 0.0},
                "risk": assess_checkpoint_risk(48.0, 0.0, 0.0, 35000).to_dict(),
            },
        ]
        summary = summarize_route_risk(cps, total_distance_miles=50.0, duration_minutes=60.0)
        self.assertEqual(summary["low_miles"], 25.0)
        self.assertEqual(summary["no_travel_miles"], 25.0)
        self.assertEqual(summary["average_risk"], 2.0)


class AnalyzeRoutesAPITests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_health_endpoint(self):
        res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    @patch("routing.services.weather.fetch_weather_series_map")
    @patch("routing.views.fetch_weather_series_map")
    @patch("routing.views.fetch_three_routes")
    @patch("routing.views.resolve_location")
    def test_analyze_routes_end_to_end_mocked(self, mock_geo, mock_routes, mock_weather_views, mock_weather_svc):
        mock_geo.side_effect = [
            {"name": "Chicago, IL", "display_name": "Chicago, Illinois, US", "lat": 41.88, "lon": -87.63},
            {"name": "Milwaukee, WI", "display_name": "Milwaukee, Wisconsin, US", "lat": 43.04, "lon": -87.91},
        ]
        mock_routes.return_value = [
            {
                "id": f"route-{i}",
                "name": f"Route {i} — via I-{80 + i}",
                "short_name": f"Route {i}",
                "via": f"I-{80 + i}",
                "distance_miles": 90.0 + i * 5,
                "duration_seconds": 5400.0 + i * 300,
                "duration_minutes": 90.0 + i * 5,
                "coords_lat_lon": [(41.88, -87.63), (42.45, -87.75 - i * 0.1), (43.04, -87.91)],
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-87.63, 41.88], [-87.75 - i * 0.1, 42.45], [-87.91, 43.04]],
                },
                "steps": [],
            }
            for i in range(1, 4)
        ]

        base_dt = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
        times = [base_dt + timedelta(hours=h) for h in range(72)]

        def fake_weather(points, forecast_days=4):
            out = {}
            for pt in points:
                out[pt] = {
                    "times": times,
                    "wind_mph": [15.0] * 72,
                    "gusts_mph": [22.0] * 72,
                    "rain_in_hr": [0.0] * 72,
                    "snow_in_hr": [0.0] * 72,
                    "temp_f": [42.0] * 72,
                    "weather_code": [1] * 72,
                    "visibility_miles": [10.0] * 72,
                }
            return out

        mock_weather_views.side_effect = fake_weather
        mock_weather_svc.side_effect = fake_weather

        res = self.client.post(
            "/api/routes/analyze/",
            {
                "origin": "Chicago, IL",
                "destination": "Milwaukee, WI",
                "departure_time": "2026-12-17T12:00:00Z",
                "load_weight_lbs": 38000,
                "sample_interval_miles": 25,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(len(body["routes"]), 3)
        self.assertTrue(body["routes"][0]["is_recommended"])
        self.assertEqual(len(body["heatmap"]["frames"]), 49)  # 0..48h inclusive
