import itertools

import pytest

from app.services.ais_matcher import AIS_DATA_UNAVAILABLE, AIS_MATCHED, UNMATCHED_CANDIDATE
from app.services.risk_scoring import LOW_PRIORITY, MAX_POINTS, REVIEW_REQUIRED, score_detection

STATUSES = (AIS_MATCHED, UNMATCHED_CANDIDATE, AIS_DATA_UNAVAILABLE)
FORBIDDEN = ("illegal", "guilty", "dark vessel")


def score(status=UNMATCHED_CANDIDATE, confidence=0.5, cfar=False, repeats=1, quality="GOOD", **kw):
    kw.setdefault("review_threshold", 50)  # tests must not depend on an env var
    return score_detection(
        ais_status=status,
        confidence=confidence,
        cfar_confirmed=cfar,
        repeat_count=repeats,
        geolocation_quality=quality,
        **kw,
    )


# ---------- the three fixture detections (values worked out by hand) ----------
@pytest.mark.parametrize(
    "status,conf,cfar,quality,expected,label",
    [
        (AIS_MATCHED, 0.87, True, "GOOD", 32, LOW_PRIORITY),             # legacy CFAR flag cannot self-corroborate
        (UNMATCHED_CANDIDATE, 0.76, False, "GOOD", 64, REVIEW_REQUIRED),  # 35 + 19 + 0 + 0 + 10
        (AIS_DATA_UNAVAILABLE, 0.69, False, "MODERATE", 22, LOW_PRIORITY),  # 0 + 17.25 + 0 + 0 + 5
    ],
)
def test_fixture_like_scores(status, conf, cfar, quality, expected, label):
    r = score(status, conf, cfar, 1, quality)
    assert r.score == expected
    assert r.review_label == label


def test_contract_example_inputs_follow_the_formula_not_the_illustrative_65():
    # 35 + 21.75 + 0 + 0 + 10 = 66.75 -> 67; client CFAR assertion is ignored.
    assert score(UNMATCHED_CANDIDATE, 0.87, True, 1, "GOOD").score == 67


def test_maximum_is_100():
    assert score(UNMATCHED_CANDIDATE, 1.0, False, 4, "GOOD", independent_corroboration=True).score == 100


def test_detector_cannot_award_itself_corroboration():
    result = score(AIS_MATCHED, 1.0, True, 1, "GOOD")
    assert result.factors["independent_corroboration"] == 0
    assert any("No independent detector" in reason for reason in result.reasons)


def test_independent_source_corroboration_uses_existing_weight():
    result = score(AIS_MATCHED, 1.0, False, 1, "GOOD", independent_corroboration=True)
    assert result.factors["independent_corroboration"] == 15


def test_minimum_is_0():
    r = score(AIS_DATA_UNAVAILABLE, 0.0, False, 1, "UNKNOWN")
    assert r.score == 0 and r.review_label == LOW_PRIORITY


# ---------- AIS mismatch points ----------
@pytest.mark.parametrize(
    "status,points",
    [(AIS_DATA_UNAVAILABLE, 0.0), (AIS_MATCHED, 0.0), (UNMATCHED_CANDIDATE, 35.0)],
)
def test_only_unmatched_candidate_gets_mismatch_points(status, points):
    assert score(status).factors["ais_mismatch"] == points


# ---------- repeat counting ----------
@pytest.mark.parametrize(
    "repeats,points",
    [(1, 0), (2, 5), (3, 10), (4, 15), (5, 15), (100, 15), (0, 0), (-3, 0)],
)
def test_repeat_points(repeats, points):
    assert score(repeats=repeats).factors["repeat_observations"] == points


# ---------- data quality ----------
@pytest.mark.parametrize(
    "quality,points",
    [("GOOD", 10), ("MODERATE", 5), ("POOR", 0), ("UNKNOWN", 0), ("WEIRD", 0)],
)
def test_quality_points(quality, points):
    assert score(quality=quality).factors["data_quality"] == points


# ---------- confidence ----------
@pytest.mark.parametrize("conf,points", [(1.5, 25.0), (-0.5, 0.0), (0.0, 0.0), (1.0, 25.0)])
def test_confidence_points_are_clamped(conf, points):
    assert score(confidence=conf).factors["detector_confidence"] == points


# ---------- label threshold and rounding ----------
def test_score_exactly_at_threshold_is_review_required():
    r = score(UNMATCHED_CANDIDATE, 0.0, False, 2, "GOOD")  # 35 + 0 + 0 + 5 + 10
    assert r.score == 50 and r.review_label == REVIEW_REQUIRED


def test_score_just_below_threshold_is_low_priority():
    r = score(UNMATCHED_CANDIDATE, 0.16, False, 1, "GOOD")  # 35 + 4 + 0 + 0 + 10
    assert r.score == 49 and r.review_label == LOW_PRIORITY


def test_threshold_is_configurable():
    r = score(AIS_DATA_UNAVAILABLE, 0.69, False, 1, "MODERATE", review_threshold=20)
    assert r.score == 22 and r.review_label == REVIEW_REQUIRED


@pytest.mark.parametrize("conf,expected", [(0.02, 1), (0.1, 3)])  # 0.5 -> 1 and 2.5 -> 3 (half up)
def test_rounding_is_half_up(conf, expected):
    assert score(AIS_DATA_UNAVAILABLE, conf, False, 1, "UNKNOWN").score == expected


def test_scoring_is_deterministic():
    a = score(UNMATCHED_CANDIDATE, 0.76, True, 3, "MODERATE", nearest_ais_distance_km=13.075)
    b = score(UNMATCHED_CANDIDATE, 0.76, True, 3, "MODERATE", nearest_ais_distance_km=13.075)
    assert a == b


# ---------- invariants over many combinations ----------
def test_invariants_hold_for_every_combination():
    for status, conf, cfar, rep, q in itertools.product(
        STATUSES, (0.0, 0.5, 1.0), (True, False), (1, 2, 9), ("GOOD", "MODERATE", "POOR", "UNKNOWN")
    ):
        r = score(status, conf, cfar, rep, q)
        assert isinstance(r.score, int) and 0 <= r.score <= 100
        for name, pts in r.factors.items():
            assert 0 <= pts <= MAX_POINTS[name]
        assert abs(r.score - sum(r.factors.values())) <= 0.6
        assert r.review_label == (REVIEW_REQUIRED if r.score >= 50 else LOW_PRIORITY)
        assert (r.factors["ais_mismatch"] > 0) == (status == UNMATCHED_CANDIDATE)
        text = " ".join(r.reasons + [r.review_label]).lower()
        assert not any(word in text for word in FORBIDDEN)


# ---------- reasons ----------
def test_unmatched_reason_uses_contract_wording():
    r = score(UNMATCHED_CANDIDATE)
    assert r.reasons[0].startswith("No corresponding AIS record inside declared AIS coverage")


def test_unavailable_reason_says_so():
    r = score(AIS_DATA_UNAVAILABLE)
    assert "unavailable" in r.reasons[0].lower()
    assert r.factors["ais_mismatch"] == 0


def test_matched_reason_includes_distance():
    r = score(AIS_MATCHED, nearest_ais_distance_km=0.0776)
    assert "0.08 km" in r.reasons[0]


def test_poor_quality_is_explained():
    assert any("reduced" in x for x in score(quality="POOR").reasons)
    assert "Geolocation quality GOOD" in score(quality="GOOD").reasons


def test_unknown_ais_status_is_rejected():
    with pytest.raises(ValueError):
        score("SOMETHING_ELSE")


def test_breakdown_shape():
    b = score(UNMATCHED_CANDIDATE, 0.76, False, 1, "GOOD").breakdown
    assert b["model"] == "review-priority-heuristic-v1"
    assert b["factors"]["ais_mismatch"] == 35.0
    assert b["total_before_rounding"] == 64.0
    assert b["max_points"]["detector_confidence"] == 25
    assert b["max_points"]["independent_corroboration"] == 15
