import pytest
from sqlalchemy import func, select

from app.models import Detection

URL = "/api/v1/detections/bulk"


def assert_error(r, status, code):
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    return body["error"]["message"]


def count_detections(session_factory):
    with session_factory() as s:
        return s.scalar(select(func.count()).select_from(Detection))


# ---------- happy path ----------
def test_sample_batch_accepted(client, batch):
    r = client.post(URL, json=batch)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["batch_id"] == "synthetic-demo-batch-001"
    assert body["detection_count"] == 3
    assert body["idempotent_replay"] is False
    assert body["scene_data_provenance"] == "SYNTHETIC"
    assert [d["detection_id"] for d in body["detections"]] == [
        "SYNTH-SHIP-001", "SYNTH-SHIP-002", "SYNTH-SHIP-003",
    ]


def test_detections_are_stored(client, session_factory, batch):
    client.post(URL, json=batch)
    assert count_detections(session_factory) == 3


def test_empty_detection_list_is_valid(client, batch):
    batch["detections"] = []
    r = client.post(URL, json=batch)
    assert r.status_code == 201
    assert r.json()["detection_count"] == 0


# ---------- numeric validation ----------
@pytest.mark.parametrize(
    "field,value",
    [
        ("latitude", 91), ("latitude", -91),
        ("longitude", 181), ("longitude", -181),
        ("confidence", 1.5), ("confidence", -0.1),
    ],
)
def test_out_of_range_numbers_rejected(client, batch, field, value):
    batch["detections"][0][field] = value
    msg = assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")
    assert field in msg


# ---------- timestamps ----------
def test_naive_timestamp_rejected(client, batch):
    batch["scene"]["acquisition_time_utc"] = "2026-11-20T04:30:00"  # no timezone
    msg = assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")
    assert "acquisition_time_utc" in msg


def test_garbage_timestamp_rejected(client, batch):
    batch["scene"]["acquisition_time_utc"] = "not-a-time"
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


def test_timezone_offset_is_normalised_to_utc(client, batch):
    batch["scene"]["acquisition_time_utc"] = "2026-11-20T10:00:00+05:30"
    r = client.post(URL, json=batch)
    assert r.status_code == 201
    ts = r.json()["detections"][0]["acquisition_time_utc"]
    assert ts in ("2026-11-20T04:30:00Z", "2026-11-20T04:30:00+00:00")


# ---------- identifiers and structure ----------
def test_missing_detection_id_rejected(client, batch):
    del batch["detections"][0]["detection_id"]
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


def test_blank_detection_id_rejected(client, batch):
    batch["detections"][0]["detection_id"] = "   "
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


def test_missing_batch_id_rejected(client, batch):
    del batch["batch_id"]
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


def test_wrong_schema_version_rejected(client, batch):
    batch["schema_version"] = "9.9"
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


def test_duplicate_detection_ids_in_batch_rejected(client, batch):
    batch["detections"][1]["detection_id"] = batch["detections"][0]["detection_id"]
    msg = assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")
    assert "duplicate" in msg


def test_malformed_json_gives_400(client):
    r = client.post(URL, content="{not json", headers={"content-type": "application/json"})
    assert_error(r, 400, "MALFORMED_JSON")


def test_unknown_route_uses_error_shape(client):
    assert_error(client.get("/api/v1/does-not-exist"), 404, "NOT_FOUND")


# ---------- backend is the authority ----------
def test_client_supplied_status_and_score_are_ignored(client, batch):
    d = batch["detections"][2]  # SYNTH-SHIP-003 is always outside AIS coverage
    d["ais_status"] = "AIS_MATCHED"
    d["risk_score"] = 99
    d["risk_reasons"] = ["client says so"]
    r = client.post(URL, json=batch)
    assert r.status_code == 201
    out = r.json()["detections"][2]
    assert out["ais_status"] != "AIS_MATCHED"
    assert out["risk_score"] != 99
    assert "client says so" not in out["risk_reasons"]


# ---------- evidence ids must not be paths ----------
@pytest.mark.parametrize("bad", ["/etc/passwd", "C:\\temp\\crop.png", "../crop.png"])
def test_evidence_path_rejected(client, batch, bad):
    batch["detections"][0]["evidence_id"] = bad
    assert_error(client.post(URL, json=batch), 422, "VALIDATION_ERROR")


# ---------- idempotency ----------
def test_repeated_batch_does_not_duplicate(client, session_factory, batch):
    first = client.post(URL, json=batch)
    second = client.post(URL, json=batch)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True
    assert second.json()["detection_count"] == 3
    assert count_detections(session_factory) == 3


def test_same_batch_id_different_content_conflicts(client, session_factory, batch):
    client.post(URL, json=batch)
    batch["detections"][0]["confidence"] = 0.10
    assert_error(client.post(URL, json=batch), 409, "BATCH_CONFLICT")
    assert count_detections(session_factory) == 3