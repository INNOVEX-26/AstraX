import copy
from pathlib import Path

import pytest

from app.main import app
from app.services.ais_store import get_ais_store, load_ais_store

DATA = Path(__file__).resolve().parent.parent / "data"
INGEST = "/api/v1/detections/bulk"
LIST = "/api/v1/detections"
SUMMARY = "/api/v1/metrics/summary"

ALL_BY_RISK = ["SYNTH-SHIP-002", "SYNTH-SHIP-001", "SYNTH-SHIP-003"]  # scores 64, 47, 22
STATUSES = ("AIS_MATCHED", "UNMATCHED_CANDIDATE", "AIS_DATA_UNAVAILABLE")


@pytest.fixture()
def loaded(client, batch):
    """Sample batch ingested with the sample AIS data. Returns the payload."""
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    app.dependency_overrides[get_ais_store] = lambda: store
    assert client.post(INGEST, json=batch).status_code == 201
    return batch


def second_batch(batch, batch_id="synthetic-demo-batch-002"):
    b = copy.deepcopy(batch)
    b["batch_id"] = batch_id  # same detection ids, different batch
    return b


def ids(resp):
    return [d["detection_id"] for d in resp.json()["detections"]]


def assert_error(r, status, code):
    assert r.status_code == status, r.text
    assert set(r.json()) == {"error"}
    assert r.json()["error"]["code"] == code


# ---------------- list ----------------
def test_list_response_shape(client, loaded):
    body = client.get(LIST).json()
    assert body["returned"] == 3 and body["total_matching"] == 3
    assert body["limit"] == 500 and body["offset"] == 0
    assert ids(client.get(LIST)) == ALL_BY_RISK  # highest risk first


@pytest.mark.parametrize(
    "params,expected",
    [
        ({}, ALL_BY_RISK),
        ({"ais_status": "AIS_MATCHED"}, ["SYNTH-SHIP-001"]),
        ({"ais_status": "UNMATCHED_CANDIDATE"}, ["SYNTH-SHIP-002"]),
        ({"ais_status": "AIS_DATA_UNAVAILABLE"}, ["SYNTH-SHIP-003"]),
        ({"min_risk": 0}, ALL_BY_RISK),
        ({"min_risk": 22}, ALL_BY_RISK),  # inclusive
        ({"min_risk": 23}, ["SYNTH-SHIP-002", "SYNTH-SHIP-001"]),
        ({"min_risk": 47}, ["SYNTH-SHIP-002", "SYNTH-SHIP-001"]),  # inclusive
        ({"min_risk": 48}, ["SYNTH-SHIP-002"]),
        ({"min_risk": 50}, ["SYNTH-SHIP-002"]),
        ({"min_risk": 100}, []),
        ({"ais_status": "UNMATCHED_CANDIDATE", "min_risk": 60}, ["SYNTH-SHIP-002"]),
        ({"ais_status": "AIS_MATCHED", "min_risk": 60}, []),
        ({"limit": 1}, ["SYNTH-SHIP-002"]),
        ({"limit": 2, "offset": 1}, ["SYNTH-SHIP-001", "SYNTH-SHIP-003"]),
        ({"offset": 5}, []),
        ({"batch_id": "no-such-batch"}, []),
    ],
)
def test_list_filters(client, loaded, params, expected):
    assert ids(client.get(LIST, params=params)) == expected


def test_batch_filter_matches_the_ingested_batch(client, loaded):
    assert ids(client.get(LIST, params={"batch_id": loaded["batch_id"]})) == ALL_BY_RISK


def test_limit_does_not_change_total_matching(client, loaded):
    body = client.get(LIST, params={"limit": 1}).json()
    assert body["returned"] == 1 and body["total_matching"] == 3


@pytest.mark.parametrize(
    "params",
    [
        {"ais_status": "BOGUS"}, {"min_risk": 101}, {"min_risk": -1}, {"min_risk": "abc"},
        {"limit": 0}, {"limit": 1001}, {"offset": -1},
    ],
)
def test_invalid_query_params_rejected(client, loaded, params):
    assert_error(client.get(LIST, params=params), 422, "VALIDATION_ERROR")


def test_list_on_empty_database(client):
    body = client.get(LIST).json()
    assert body == {"detections": [], "returned": 0, "total_matching": 0, "limit": 500, "offset": 0}


# ---------------- detail ----------------
def test_detail_returns_the_record(client, loaded):
    r = client.get(f"{LIST}/SYNTH-SHIP-002")
    assert r.status_code == 200
    d = r.json()
    assert d["ais_status"] == "UNMATCHED_CANDIDATE" and d["risk_score"] == 64
    assert d["ais_data_provenance"] == "SYNTHETIC"


def test_detail_missing_id_is_404(client, loaded):
    assert_error(client.get(f"{LIST}/NOPE"), 404, "DETECTION_NOT_FOUND")


def test_detail_with_wrong_batch_is_404(client, loaded):
    assert_error(client.get(f"{LIST}/SYNTH-SHIP-001", params={"batch_id": "other"}), 404, "DETECTION_NOT_FOUND")


def test_detail_with_right_batch_works(client, loaded):
    r = client.get(f"{LIST}/SYNTH-SHIP-001", params={"batch_id": loaded["batch_id"]})
    assert r.status_code == 200


def test_ambiguous_detection_id_needs_batch_id(client, loaded):
    client.post(INGEST, json=second_batch(loaded))
    assert_error(client.get(f"{LIST}/SYNTH-SHIP-001"), 409, "AMBIGUOUS_DETECTION_ID")
    r = client.get(f"{LIST}/SYNTH-SHIP-001", params={"batch_id": "synthetic-demo-batch-002"})
    assert r.status_code == 200 and r.json()["batch_id"] == "synthetic-demo-batch-002"


# ---------------- summary ----------------
def test_summary_of_sample_batch(client, loaded):
    s = client.get(SUMMARY).json()
    assert s["total_detections"] == 3
    assert s["by_ais_status"] == {
        "AIS_MATCHED": 1, "UNMATCHED_CANDIDATE": 1, "AIS_DATA_UNAVAILABLE": 1,
    }
    assert s["high_priority_count"] == 1
    assert s["batch_count"] == 1
    assert s["scene_data_provenance"] == {"SYNTHETIC": 3}
    assert isinstance(s["review_threshold"], int)
    assert s["batch_id"] is None


def test_summary_on_empty_database(client):
    s = client.get(SUMMARY).json()
    assert s["total_detections"] == 0
    assert s["by_ais_status"] == {status: 0 for status in STATUSES}
    assert s["high_priority_count"] == 0 and s["batch_count"] == 0
    assert s["scene_data_provenance"] == {}


def test_summary_for_unknown_batch_is_zeros_not_an_error(client, loaded):
    r = client.get(SUMMARY, params={"batch_id": "no-such-batch"})
    assert r.status_code == 200
    assert r.json()["total_detections"] == 0 and r.json()["batch_count"] == 0


# ---------------- everything agrees ----------------
def test_list_detail_and_summary_agree(client, loaded):
    b1, b2 = loaded["batch_id"], "synthetic-demo-batch-002"
    client.post(INGEST, json=second_batch(loaded, b2))

    listing = client.get(LIST, params={"limit": 1000}).json()
    dets = listing["detections"]
    summary = client.get(SUMMARY).json()

    # totals
    assert summary["total_detections"] == listing["total_matching"] == len(dets) == 6
    assert sum(summary["by_ais_status"].values()) == summary["total_detections"]
    assert summary["batch_count"] == 2

    # per-status counts: summary == filtered list == counted from the full list
    for status in STATUSES:
        filtered = client.get(LIST, params={"ais_status": status}).json()["total_matching"]
        counted = sum(1 for d in dets if d["ais_status"] == status)
        assert summary["by_ais_status"][status] == filtered == counted == 2

    # high priority == records labelled REVIEW_REQUIRED
    labelled = sum(1 for d in dets if d["review_label"] == "REVIEW_REQUIRED")
    assert summary["high_priority_count"] == labelled == 2

    # each detail record is identical to its list record
    for d in dets:
        detail = client.get(f"{LIST}/{d['detection_id']}", params={"batch_id": d["batch_id"]})
        assert detail.json() == d

    # batch-filtered summary agrees with batch-filtered list
    for bid in (b1, b2):
        s = client.get(SUMMARY, params={"batch_id": bid}).json()
        lst = client.get(LIST, params={"batch_id": bid}).json()
        assert s["total_detections"] == lst["total_matching"] == 3
        assert s["batch_count"] == 1 and s["batch_id"] == bid
        assert s["by_ais_status"] == {status: 1 for status in STATUSES}


def test_retry_does_not_change_the_counts(client, loaded):
    client.post(INGEST, json=loaded)  # idempotent replay
    assert client.get(SUMMARY).json()["total_detections"] == 3
    assert client.get(LIST).json()["total_matching"] == 3