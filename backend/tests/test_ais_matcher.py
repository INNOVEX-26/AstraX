from datetime import datetime, timedelta, timezone

import pytest

from app.services.ais_loader import AisRecord
from app.services.ais_matcher import (
    AIS_DATA_UNAVAILABLE,
    AIS_MATCHED,
    UNMATCHED_CANDIDATE,
    haversine_km,
    match_detection,
)
from app.services.ais_store import AisStore
from app.services.coverage import AisCoverage

T0 = datetime(2026, 11, 20, 4, 30, tzinfo=timezone.utc)
LAT, LON = 13.0, 80.0  # a detection inside the demo coverage box


def rec(lat, lon, t=T0, mmsi="999000001"):
    return AisRecord(mmsi, t, lat, lon, None, None, "SYNTHETIC DEMO AIS", True)


def make_store(records, with_coverage=True, **cov_over):
    base = {
        "source_name": "SYNTHETIC DEMO AIS",
        "data_provenance": "SYNTHETIC",
        "coverage_declared": True,
        "time_start_utc": "2026-11-20T04:00:00Z",
        "time_end_utc": "2026-11-20T05:00:00Z",
        "bbox": {"min_longitude": 79.5, "min_latitude": 12.5,
                 "max_longitude": 81.0, "max_latitude": 13.5},
    }
    base.update(cov_over)
    cov = AisCoverage.model_validate(base) if with_coverage else None
    return AisStore(records=records, coverage=cov)


def match(store, lat=LAT, lon=LON, when=T0, **kw):
    return match_detection(lat, lon, when, store, **kw)


# ---------- haversine ----------
def test_haversine_zero_distance():
    assert haversine_km(13, 80, 13, 80) == 0.0


def test_haversine_one_degree_of_latitude():
    assert haversine_km(0, 0, 1, 0) == pytest.approx(111.195, abs=0.01)


def test_haversine_is_symmetric():
    assert haversine_km(13.1, 80.4, 13.2, 80.55) == pytest.approx(
        haversine_km(13.2, 80.55, 13.1, 80.4), abs=1e-9
    )


def test_haversine_across_antimeridian():
    assert haversine_km(0, 179.9, 0, -179.9) == pytest.approx(22.239, abs=0.01)


# ---------- matched ----------
def test_exact_position_and_time_matches():
    res = match(make_store([rec(LAT, LON)]))
    assert res.status == AIS_MATCHED
    assert res.nearest_ais_distance_km == 0.0
    assert res.nearest_ais_timestamp_utc == T0
    assert res.ais_source == "SYNTHETIC DEMO AIS"
    assert res.ais_data_provenance == "SYNTHETIC"


def test_nearest_record_is_the_one_reported():
    res = match(make_store([rec(13.03, 80.0, mmsi="1"), rec(13.01, 80.0, mmsi="2")]))
    assert res.status == AIS_MATCHED
    assert res.nearest_ais_distance_km == pytest.approx(haversine_km(LAT, LON, 13.01, 80.0), abs=0.001)


# ---------- exact boundaries ----------
def test_radius_boundary_is_inclusive():
    d = haversine_km(LAT, LON, 13.04, 80.0)
    store = make_store([rec(13.04, 80.0)])
    assert match(store, radius_km=d).status == AIS_MATCHED
    assert match(store, radius_km=d - 1e-6).status == UNMATCHED_CANDIDATE


@pytest.mark.parametrize("offset", [timedelta(minutes=-30), timedelta(minutes=30)])
def test_time_window_boundary_is_inclusive(offset):
    assert match(make_store([rec(LAT, LON, t=T0 + offset)])).status == AIS_MATCHED


@pytest.mark.parametrize("seconds", [-(30 * 60 + 1), 30 * 60 + 1])
def test_one_second_outside_window_is_not_a_match(seconds):
    res = match(make_store([rec(LAT, LON, t=T0 + timedelta(seconds=seconds))]))
    assert res.status == UNMATCHED_CANDIDATE
    assert res.nearest_ais_distance_km is None


# ---------- unmatched ----------
def test_stale_record_is_unmatched_not_unavailable():
    res = match(make_store([rec(LAT, LON, t=T0 - timedelta(hours=2))]))
    assert res.status == UNMATCHED_CANDIDATE
    assert res.nearest_ais_distance_km is None


def test_wrong_area_record_is_unmatched_and_nearest_is_reported():
    res = match(make_store([rec(13.2, 80.1)]))
    assert res.status == UNMATCHED_CANDIDATE
    assert res.nearest_ais_distance_km == pytest.approx(haversine_km(LAT, LON, 13.2, 80.1), abs=0.001)
    assert res.nearest_ais_distance_km > 5
    assert res.nearest_ais_timestamp_utc == T0


def test_larger_radius_can_turn_unmatched_into_matched():
    store = make_store([rec(13.1, 80.0)])  # about 11 km away
    assert match(store).status == UNMATCHED_CANDIDATE
    assert match(store, radius_km=20).status == AIS_MATCHED


# ---------- unavailable (never "unmatched") ----------
def test_perfect_record_outside_coverage_area_is_unavailable():
    res = match(make_store([rec(13.7, 80.0)]), lat=13.7, lon=80.0)  # box ends at 13.5
    assert res.status == AIS_DATA_UNAVAILABLE
    assert res.nearest_ais_distance_km is None and res.nearest_ais_timestamp_utc is None


def test_outside_coverage_time_is_unavailable():
    late = T0 + timedelta(minutes=60)  # 05:30, coverage ends 05:00
    assert match(make_store([rec(LAT, LON, t=late)]), when=late).status == AIS_DATA_UNAVAILABLE


def test_coverage_not_declared_is_unavailable():
    assert match(make_store([rec(LAT, LON)], coverage_declared=False)).status == AIS_DATA_UNAVAILABLE


def test_no_coverage_metadata_is_unavailable():
    assert match(make_store([rec(LAT, LON)], with_coverage=False)).status == AIS_DATA_UNAVAILABLE


def test_empty_ais_data_is_unavailable_never_unmatched():
    assert match(make_store([])).status == AIS_DATA_UNAVAILABLE


def test_naive_detection_time_is_unavailable():
    naive = datetime(2026, 11, 20, 4, 30)
    assert match(make_store([rec(LAT, LON)]), when=naive).status == AIS_DATA_UNAVAILABLE


def test_non_utc_detection_time_is_converted():
    ist = datetime.fromisoformat("2026-11-20T10:00:00+05:30")  # = 04:30 UTC
    assert match(make_store([rec(LAT, LON)]), when=ist).status == AIS_MATCHED


def test_unavailable_result_still_carries_provenance():
    res = match(make_store([rec(13.7, 80.0)]), lat=13.7, lon=80.0)
    assert res.ais_data_provenance == "SYNTHETIC"
    assert res.ais_source == "SYNTHETIC DEMO AIS"


def test_missing_acquisition_time_is_unavailable_with_explanation():
    res = match(make_store([rec(LAT, LON)]), when=None)
    assert res.status == AIS_DATA_UNAVAILABLE
    assert "unknown" in res.reason.lower()


def test_multiple_possible_ais_positions_are_counted():
    res = match(make_store([rec(13.001, 80.0, mmsi="1"), rec(13.002, 80.0, mmsi="2")]))
    assert res.status == AIS_MATCHED
    assert res.candidate_count == 2
    assert res.nearest_ais_mmsi == "1"


def test_bracketed_track_with_consistent_course_speed_is_interpolated():
    before = AisRecord("123", T0 - timedelta(minutes=10), 13.0, 80.0, 6.0, 90.0, "synthetic", True)
    after = AisRecord("123", T0 + timedelta(minutes=10), 13.0, 80.0333, 6.0, 90.0, "synthetic", True)
    res = match(make_store([before, after]), lat=13.0, lon=80.01665)
    assert res.status == AIS_MATCHED
    assert res.interpolation_applied is True
    assert res.interpolation_method == "bracketed_linear_same_mmsi"
    assert res.interpolation_uncertainty_km > 0
    assert "not a confidence bound" in res.reason
