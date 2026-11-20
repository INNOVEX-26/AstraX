"""
Review-priority heuristic (0-100). NOT a probability of illegal activity.
Pure function: same inputs always give the same output, no I/O, no globals mutated.
"""
import math
from dataclasses import dataclass
from typing import Optional

from app.config import REVIEW_THRESHOLD
from app.services.ais_matcher import AIS_MATCHED, AIS_STATUSES, UNMATCHED_CANDIDATE

RISK_MODEL = "review-priority-heuristic-v1"

MAX_POINTS = {
    "ais_mismatch": 35,
    "detector_confidence": 25,
    "independent_corroboration": 15,
    "repeat_observations": 15,
    "data_quality": 10,
}
POINTS_PER_EXTRA_OBSERVATION = 5
QUALITY_POINTS = {"GOOD": 10.0, "MODERATE": 5.0, "POOR": 0.0, "UNKNOWN": 0.0}

REVIEW_REQUIRED = "REVIEW_REQUIRED"
LOW_PRIORITY = "LOW_PRIORITY"


@dataclass(frozen=True)
class RiskResult:
    score: int
    review_label: str
    factors: dict  # factor name -> points (rounded to 2 decimals)
    reasons: list  # human-readable, non-accusatory explanations

    @property
    def breakdown(self) -> dict:
        return {
            "model": RISK_MODEL,
            "factors": dict(self.factors),
            "max_points": dict(MAX_POINTS),
            "total_before_rounding": round(sum(self.factors.values()), 2),
        }


def score_detection(
    *,
    ais_status: str,
    confidence: float,
    cfar_confirmed: bool,
    repeat_count: int,
    geolocation_quality: str,
    independent_corroboration: bool = False,
    nearest_ais_distance_km: Optional[float] = None,  # only used in the explanation text
    review_threshold: int = REVIEW_THRESHOLD,
) -> RiskResult:
    if ais_status not in AIS_STATUSES:
        raise ValueError(f"unknown ais_status: {ais_status!r}")

    conf = float(confidence)
    conf = min(1.0, max(0.0, conf)) if math.isfinite(conf) else 0.0
    repeats = max(1, int(repeat_count))
    quality = geolocation_quality if geolocation_quality in QUALITY_POINTS else "UNKNOWN"

    mismatch = float(MAX_POINTS["ais_mismatch"]) if ais_status == UNMATCHED_CANDIDATE else 0.0
    confidence_pts = MAX_POINTS["detector_confidence"] * conf
    # Legacy client-side `cfar_confirmed` is intentionally ignored: a detector
    # cannot independently corroborate its own output.
    corroboration_pts = float(MAX_POINTS["independent_corroboration"]) if independent_corroboration else 0.0
    repeat_pts = float(
        min(MAX_POINTS["repeat_observations"], POINTS_PER_EXTRA_OBSERVATION * (repeats - 1))
    )
    quality_pts = QUALITY_POINTS[quality]

    total = mismatch + confidence_pts + corroboration_pts + repeat_pts + quality_pts
    score = int(math.floor(round(total, 6) + 0.5))  # round half up, deterministic
    score = max(0, min(100, score))
    label = REVIEW_REQUIRED if score >= review_threshold else LOW_PRIORITY

    factors = {
        "ais_mismatch": round(mismatch, 2),
        "detector_confidence": round(confidence_pts, 2),
        "independent_corroboration": round(corroboration_pts, 2),
        "repeat_observations": round(repeat_pts, 2),
        "data_quality": round(quality_pts, 2),
    }

    reasons = []
    if ais_status == UNMATCHED_CANDIDATE:
        reasons.append(
            "No corresponding AIS record inside declared AIS coverage "
            "(candidate for human review; AIS data may be incomplete)"
        )
    elif ais_status == AIS_MATCHED:
        if nearest_ais_distance_km is not None:
            reasons.append(
                f"Matched an AIS record {nearest_ais_distance_km:.2f} km from the detection; "
                "no mismatch points added"
            )
        else:
            reasons.append("Matched an AIS record; no mismatch points added")
    else:
        reasons.append(
            "AIS comparison unavailable (no declared AIS coverage for this place and time); "
            "no mismatch points added"
        )
    reasons.append(
        f"Detector confidence {conf:.2f} (a detector score, not a calibrated probability)"
    )
    reasons.append(
        "Corroborated by an independent detector source"
        if independent_corroboration
        else "No independent detector corroboration was established"
    )
    reasons.append(
        f"Observed in {repeats} independent scenes or observations"
        if repeats > 1
        else "No repeat observation across independent scenes"
    )
    if quality == "GOOD":
        reasons.append("Geolocation quality GOOD")
    else:
        reasons.append(f"Geolocation quality {quality}: data-quality contribution reduced")

    return RiskResult(score=score, review_label=label, factors=factors, reasons=reasons)
