"""
Weather risk classification, load-adjusted hazard rules, and route ranking engine.

Implements the exact Weather-Aware Truck Routing thresholds:
- Wind (mph): <25 Low, 25-34.99 Moderate, 35-44.99 High, 45-54.99 Severe, >=55 No Travel
- Rain (in/hr): <0.10 Low, 0.10-0.25 Moderate, 0.25-0.50 High, 0.50-1.00 Severe, >1.00 No Travel
- Snow (in/hr): <0.5 Low, 0.5-1.0 Moderate, 1.0-2.0 High, 2.0-3.0 Severe, >3.0 No Travel

Load rules:
- >=55 mph -> No Travel for any load
- 45-54 mph + >30,000 lb -> No Travel
- 35-44 mph + >40,000 lb -> Severe
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return RISK_LABELS[self]

    @property
    def slug(self) -> str:
        return RISK_SLUGS[self]


RISK_LABELS: dict[RiskLevel, str] = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}

RISK_SLUGS: dict[RiskLevel, str] = {
    RiskLevel.LOW: "low",
    RiskLevel.MODERATE: "moderate",
    RiskLevel.HIGH: "high",
    RiskLevel.SEVERE: "severe",
    RiskLevel.NO_TRAVEL: "no_travel",
}


@dataclass(frozen=True)
class CheckpointRiskAssessment:
    level: RiskLevel
    label: str
    slug: str
    score: int
    wind_risk: RiskLevel
    rain_risk: RiskLevel
    snow_risk: RiskLevel
    load_escalated: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.label,
            "slug": self.slug,
            "score": self.score,
            "wind_risk": self.wind_risk.label,
            "rain_risk": self.rain_risk.label,
            "snow_risk": self.snow_risk.label,
            "load_escalated": self.load_escalated,
            "reasons": list(self.reasons),
        }


def classify_wind(wind_mph: float, load_weight_lbs: float) -> tuple[RiskLevel, bool, str | None]:
    """Classify wind risk in mph, applying truck load-weight escalation rules."""
    w = max(0.0, float(wind_mph or 0.0))
    weight = max(0.0, float(load_weight_lbs or 0.0))

    if w >= 55.0:
        return (
            RiskLevel.NO_TRAVEL,
            False,
            f"Wind {w:.1f} mph (>=55 mph -> No Travel for any load)",
        )
    if w >= 45.0:
        if weight > 30000.0:
            return (
                RiskLevel.NO_TRAVEL,
                True,
                f"Wind {w:.1f} mph + load {weight:,.0f} lb (>30,000 lb -> No Travel)",
            )
        return (
            RiskLevel.SEVERE,
            False,
            f"Wind {w:.1f} mph (45-54 mph -> Severe)",
        )
    if w >= 35.0:
        if weight > 40000.0:
            return (
                RiskLevel.SEVERE,
                True,
                f"Wind {w:.1f} mph + load {weight:,.0f} lb (>40,000 lb -> Severe)",
            )
        return (
            RiskLevel.HIGH,
            False,
            f"Wind {w:.1f} mph (35-44 mph -> High)",
        )
    if w >= 25.0:
        return (
            RiskLevel.MODERATE,
            False,
            f"Wind {w:.1f} mph (25-34 mph -> Moderate)",
        )
    return RiskLevel.LOW, False, None


def classify_rain(rain_in_hr: float) -> tuple[RiskLevel, str | None]:
    """Classify rain intensity risk in inches/hour."""
    r = max(0.0, float(rain_in_hr or 0.0))

    if r > 1.00:
        return RiskLevel.NO_TRAVEL, f"Rain {r:.2f} in/hr (>1.00 in/hr -> No Travel)"
    if r > 0.50:
        return RiskLevel.SEVERE, f"Rain {r:.2f} in/hr (0.50-1.00 in/hr -> Severe)"
    if r > 0.25:
        return RiskLevel.HIGH, f"Rain {r:.2f} in/hr (0.25-0.50 in/hr -> High)"
    if r >= 0.10:
        return RiskLevel.MODERATE, f"Rain {r:.2f} in/hr (0.10-0.25 in/hr -> Moderate)"
    return RiskLevel.LOW, None


def classify_snow(snow_in_hr: float) -> tuple[RiskLevel, str | None]:
    """Classify snowfall rate risk in inches/hour."""
    s = max(0.0, float(snow_in_hr or 0.0))

    if s > 3.0:
        return RiskLevel.NO_TRAVEL, f"Snow {s:.2f} in/hr (>3.0 in/hr -> No Travel)"
    if s > 2.0:
        return RiskLevel.SEVERE, f"Snow {s:.2f} in/hr (2.0-3.0 in/hr -> Severe)"
    if s > 1.0:
        return RiskLevel.HIGH, f"Snow {s:.2f} in/hr (1.0-2.0 in/hr -> High)"
    if s >= 0.5:
        return RiskLevel.MODERATE, f"Snow {s:.2f} in/hr (0.5-1.0 in/hr -> Moderate)"
    return RiskLevel.LOW, None


def assess_checkpoint_risk(
    wind_mph: float,
    rain_in_hr: float,
    snow_in_hr: float,
    load_weight_lbs: float,
) -> CheckpointRiskAssessment:
    """Compute overall checkpoint risk from wind, rain, snow, and truck load weight."""
    wind_risk, load_escalated, wind_reason = classify_wind(wind_mph, load_weight_lbs)
    rain_risk, rain_reason = classify_rain(rain_in_hr)
    snow_risk, snow_reason = classify_snow(snow_in_hr)

    overall = max(wind_risk, rain_risk, snow_risk)
    reasons = tuple(r for r in (wind_reason, rain_reason, snow_reason) if r is not None)
    if not reasons:
        reasons = ("Clear conditions (<25 mph wind, <0.10 in/hr rain, <0.5 in/hr snow)",)

    return CheckpointRiskAssessment(
        level=overall,
        label=overall.label,
        slug=overall.slug,
        score=int(overall),
        wind_risk=wind_risk,
        rain_risk=rain_risk,
        snow_risk=snow_risk,
        load_escalated=load_escalated,
        reasons=reasons,
    )


def summarize_route_risk(
    checkpoints: list[dict[str, Any]],
    total_distance_miles: float,
    duration_minutes: float,
) -> dict[str, Any]:
    """
    Aggregate segment mileage by risk category and compute distance-weighted average risk.

    Each checkpoint has `segment_miles` summing to `total_distance_miles`.
    """
    miles_by_slug: dict[str, float] = {
        "low": 0.0,
        "moderate": 0.0,
        "high": 0.0,
        "severe": 0.0,
        "no_travel": 0.0,
    }
    weighted_risk_sum = 0.0
    total_segment_miles = 0.0
    max_risk_score = 0
    max_wind_mph = 0.0
    max_rain_in_hr = 0.0
    max_snow_in_hr = 0.0
    load_escalations = 0

    for cp in checkpoints:
        seg_miles = float(cp.get("segment_miles", 0.0))
        risk = cp["risk"]
        slug = risk["slug"]
        score = int(risk["score"])

        miles_by_slug[slug] = miles_by_slug.get(slug, 0.0) + seg_miles
        weighted_risk_sum += score * seg_miles
        total_segment_miles += seg_miles
        if score > max_risk_score:
            max_risk_score = score

        weather = cp.get("weather", {})
        max_wind_mph = max(max_wind_mph, float(weather.get("wind_mph", 0.0)))
        max_rain_in_hr = max(max_rain_in_hr, float(weather.get("rain_in_hr", 0.0)))
        max_snow_in_hr = max(max_snow_in_hr, float(weather.get("snow_in_hr", 0.0)))
        if risk.get("load_escalated"):
            load_escalations += 1

    denom = total_segment_miles if total_segment_miles > 0 else max(total_distance_miles, 1.0)
    avg_risk = weighted_risk_sum / denom
    max_level = RiskLevel(max_risk_score)

    return {
        "distance_miles": round(total_distance_miles, 1),
        "duration_minutes": round(duration_minutes, 1),
        "average_risk": round(avg_risk, 3),
        "max_risk_level": max_level.label,
        "max_risk_slug": max_level.slug,
        "no_travel_miles": round(miles_by_slug["no_travel"], 1),
        "severe_miles": round(miles_by_slug["severe"], 1),
        "high_miles": round(miles_by_slug["high"], 1),
        "moderate_miles": round(miles_by_slug["moderate"], 1),
        "low_miles": round(miles_by_slug["low"], 1),
        "max_wind_mph": round(max_wind_mph, 1),
        "max_rain_in_hr": round(max_rain_in_hr, 2),
        "max_snow_in_hr": round(max_snow_in_hr, 2),
        "load_escalations": load_escalations,
        "checkpoint_count": len(checkpoints),
    }


def route_ranking_key(route_summary: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """
    Sort key implementing route recommendation priority:
    0. Fewest No Travel miles (safety gate above Severe)
    1. Fewest Severe miles
    2. Fewest High miles
    3. Lowest average risk
    4. Shortest travel time
    """
    return (
        float(route_summary.get("no_travel_miles", 0.0)),
        float(route_summary.get("severe_miles", 0.0)),
        float(route_summary.get("high_miles", 0.0)),
        float(route_summary.get("average_risk", 0.0)),
        float(route_summary.get("duration_minutes", 0.0)),
    )


def rank_and_recommend_routes(routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Rank analyzed routes using the exact priority order and attach rank + recommendation reason.
    """
    if not routes:
        return routes

    ordered = sorted(routes, key=lambda r: route_ranking_key(r["summary"]))
    best = ordered[0]
    best_summary = best["summary"]

    for idx, route in enumerate(ordered):
        rank = idx + 1
        route["rank"] = rank
        route["is_recommended"] = rank == 1
        route["recommendation_reason"] = _build_recommendation_reason(route, ordered, idx)

    # Preserve original route metadata while returning routes sorted by rank (best first)
    # Frontend can display #1 Recommended first cleanly.
    if best_summary["no_travel_miles"] > 0:
        ordered[0]["safety_warning"] = (
            f"All routes contain No Travel conditions (best option still has "
            f"{best_summary['no_travel_miles']:.1f} No Travel mi). Delay departure if possible."
        )
    else:
        ordered[0]["safety_warning"] = None

    return ordered


def _build_recommendation_reason(
    route: dict[str, Any],
    ordered: list[dict[str, Any]],
    idx: int,
) -> str:
    s = route["summary"]
    if idx == 0:
        if len(ordered) == 1:
            return "Only available route."
        runner_up = ordered[1]["summary"]
        if s["no_travel_miles"] < runner_up["no_travel_miles"]:
            return (
                f"Avoids No Travel hazards ({s['no_travel_miles']:.1f} mi vs "
                f"{runner_up['no_travel_miles']:.1f} mi on next best)."
            )
        if s["severe_miles"] < runner_up["severe_miles"]:
            return (
                f"Fewest Severe miles ({s['severe_miles']:.1f} mi vs "
                f"{runner_up['severe_miles']:.1f} mi on alternative)."
            )
        if s["high_miles"] < runner_up["high_miles"]:
            return (
                f"Tied on Severe miles ({s['severe_miles']:.1f} mi); fewer High-risk miles "
                f"({s['high_miles']:.1f} mi vs {runner_up['high_miles']:.1f} mi)."
            )
        if s["average_risk"] < runner_up["average_risk"]:
            return (
                f"Lowest average weather risk ({s['average_risk']:.2f} vs "
                f"{runner_up['average_risk']:.2f}) with {s['severe_miles']:.1f} Severe mi."
            )
        return (
            f"Fastest travel time ({_format_duration(s['duration_minutes'])}) "
            f"with equivalent low weather risk."
        )

    best_s = ordered[0]["summary"]
    if s["no_travel_miles"] > best_s["no_travel_miles"]:
        return f"+{s['no_travel_miles'] - best_s['no_travel_miles']:.1f} more No Travel mi than #1."
    if s["severe_miles"] > best_s["severe_miles"]:
        return f"+{s['severe_miles'] - best_s['severe_miles']:.1f} more Severe mi than #1."
    if s["high_miles"] > best_s["high_miles"]:
        return f"+{s['high_miles'] - best_s['high_miles']:.1f} more High-risk mi than #1."
    if s["average_risk"] > best_s["average_risk"]:
        return f"Higher average risk ({s['average_risk']:.2f} vs {best_s['average_risk']:.2f})."
    return (
        f"+{s['duration_minutes'] - best_s['duration_minutes']:.0f} min slower "
        f"at equal weather risk."
    )


def _format_duration(minutes: float) -> str:
    total_mins = int(round(minutes))
    hrs, mins = divmod(total_mins, 60)
    if hrs == 0:
        return f"{mins}m"
    return f"{hrs}h {mins}m"
