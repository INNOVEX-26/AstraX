from pathlib import Path

import pytest

from app.main import app
from app.services.ais_store import AisStore, get_ais_store, load_ais_store

DATA = Path(__file__).resolve().parent.parent / "data"
URL = "/api/v1/detections/bulk"


def by_id(resp):
    return {d["detection_id"]: d for d in resp.json()["detections"]}


@pytest.fixture()
def sample_store():
    store = load_ais_store(DATA / "sample_ais.csv", DATA / "sample_ais_coverage.json")
    app.dependency_overrides[get_ais_store] = lambda: store
    return store


def test_fixture_scores_and_labels(client, batch, sample_store):
    d = by_id(client.post(URL, json=batch))
    assert (d["SYNTH-SHIP-001"]["risk_score"], d["SYNTH-SHIP-001"]["review_label"]) == (32, "LOW_PRIORITY")
    assert (d["SYNTH-SHIP-002"]["risk_score"], d["SYNTH-SHIP-002"]["review_label"]) == (64, "REVIEW_REQUIRED")
    assert (d["SYNTH-SHIP-003"]["risk_score"], d["SYNTH-SHIP-003"]["review_label"]) == (22, "LOW_PRIORITY")


def test_breakdown_is_returned(client, batch, sample_store):
    b = by_id(client.post(URL, json=batch))["SYNTH-SHIP-001"]["risk_breakdown"]
    assert b["model"] == "review-priority-heuristic-v1"
    f = b["factors"]
    assert f["ais_mismatch"] == 0
    assert f["detector_confidence"] == pytest.approx(21.75)
    assert f["independent_corroboration"] == 0
    assert f["repeat_observations"] == 0
    assert f["data_quality"] == 10


def test_reasons_are_returned(client, batch, sample_store):
    d = by_id(client.post(URL, json=batch))
    assert d["SYNTH-SHIP-002"]["risk_reasons"][0].startswith(
        "No corresponding AIS record inside declared AIS coverage"
    )
    assert "unavailable" in d["SYNTH-SHIP-003"]["risk_reasons"][0].lower()
    assert d["SYNTH-SHIP-003"]["risk_breakdown"]["factors"]["ais_mismatch"] == 0


def test_client_supplied_score_is_ignored(client, batch, sample_store):
    batch["detections"][2]["risk_score"] = 99
    batch["detections"][2]["review_label"] = "REVIEW_REQUIRED"
    d = by_id(client.post(URL, json=batch))["SYNTH-SHIP-003"]
    assert d["risk_score"] == 22
    assert d["review_label"] == "LOW_PRIORITY"


def test_no_ais_data_gives_zero_mismatch_points(client, batch):
    app.dependency_overrides[get_ais_store] = lambda: AisStore()
    dets = client.post(URL, json=batch).json()["detections"]
    assert all(d["risk_breakdown"]["factors"]["ais_mismatch"] == 0 for d in dets)
    assert [d["risk_score"] for d in dets] == [32, 29, 22]


def test_retry_returns_the_same_stored_scores(client, batch, sample_store):
    first = by_id(client.post(URL, json=batch))
    second = by_id(client.post(URL, json=batch))
    for key in first:
        assert second[key]["risk_score"] == first[key]["risk_score"]
        assert second[key]["risk_breakdown"] == first[key]["risk_breakdown"]
