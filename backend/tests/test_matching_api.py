from pathlib import Path

import pytest

from app.main import app
from app.services.ais_store import AisStore, get_ais_store, load_ais_store

DATA = Path(__file__).resolve().parent.parent / "data"
URL = "/api/v1/detections/bulk"


def by_id(resp):
    return {d["detection_id"]: d for d in resp.json()["detections"]}


def is_0429(ts):
    return ts.replace("Z", "+00:00") == "2026-11-20T04:29:00+00:00"


@pytest.fixture()
def sample_store():
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    app.dependency_overrides[get_ais_store] = lambda: store
    return store


def test_three_fixture_detections_get_three_statuses(client, batch, sample_store):
    r = client.post(URL, json=batch)
    assert r.status_code == 201
    d = by_id(r)
    assert d["SYNTH-SHIP-001"]["ais_status"] == "AIS_MATCHED"
    assert d["SYNTH-SHIP-002"]["ais_status"] == "UNMATCHED_CANDIDATE"
    assert d["SYNTH-SHIP-003"]["ais_status"] == "AIS_DATA_UNAVAILABLE"


def test_matched_detection_details(client, batch, sample_store):
    d = by_id(client.post(URL, json=batch))["SYNTH-SHIP-001"]
    assert d["nearest_ais_distance_km"] == pytest.approx(0.078, abs=0.001)
    assert is_0429(d["nearest_ais_timestamp_utc"])
    assert d["ais_source"] == "SYNTHETIC DEMO AIS"


def test_unmatched_reports_nearest_row_in_time_window(client, batch, sample_store):
    d = by_id(client.post(URL, json=batch))["SYNTH-SHIP-002"]
    assert d["nearest_ais_distance_km"] == pytest.approx(13.075, abs=0.01)
    assert is_0429(d["nearest_ais_timestamp_utc"])


def test_unavailable_has_no_nearest_fields(client, batch, sample_store):
    d = by_id(client.post(URL, json=batch))["SYNTH-SHIP-003"]
    assert d["nearest_ais_distance_km"] is None
    assert d["nearest_ais_timestamp_utc"] is None


def test_every_result_is_labelled_synthetic(client, batch, sample_store):
    for d in client.post(URL, json=batch).json()["detections"]:
        assert d["ais_data_provenance"] == "SYNTHETIC"


def test_no_ais_data_means_everything_unavailable(client, batch):
    app.dependency_overrides[get_ais_store] = lambda: AisStore()
    dets = client.post(URL, json=batch).json()["detections"]
    assert [d["ais_status"] for d in dets] == ["AIS_DATA_UNAVAILABLE"] * 3


def test_retry_returns_the_same_stored_statuses(client, batch, sample_store):
    first = by_id(client.post(URL, json=batch))
    second_resp = client.post(URL, json=batch)
    assert second_resp.status_code == 200
    second = by_id(second_resp)
    for key in first:
        assert second[key]["ais_status"] == first[key]["ais_status"]