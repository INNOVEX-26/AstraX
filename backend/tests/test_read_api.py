from copy import deepcopy

from app.services.ais_matcher import AIS_DATA_UNAVAILABLE


def test_missing_time_and_unknown_provenance_are_preserved(client, batch):
    batch["batch_id"] = "unknown-time-unknown-provenance"
    batch["scene"]["acquisition_time_utc"] = None
    batch["scene"]["data_provenance"] = "UNKNOWN"
    response = client.post("/api/v1/detections/bulk", json=batch)
    assert response.status_code == 201, response.text
    item = response.json()["detections"][0]
    assert item["acquisition_time_utc"] is None
    assert item["scene_data_provenance"] == "UNKNOWN"
    assert item["ais_status"] == AIS_DATA_UNAVAILABLE
    assert "unknown" in item["ais_status_reason"].lower()


def test_detection_list_filters_and_limit(client, batch):
    client.post("/api/v1/detections/bulk", json=batch)
    response = client.get("/api/v1/detections", params={"batch_id": batch["batch_id"], "limit": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2 and body["limit"] == 2 and body["truncated"] is True
    high = client.get("/api/v1/detections", params={"min_review_priority_score": 60})
    assert [item["detection_id"] for item in high.json()["detections"]] == ["SYNTH-SHIP-002"]
    unmatched = client.get("/api/v1/detections", params={"ais_status": "UNMATCHED_CANDIDATE"})
    assert len(unmatched.json()["detections"]) == 1


def test_min_risk_compatibility_alias(client, batch):
    client.post("/api/v1/detections/bulk", json=batch)
    response = client.get("/api/v1/detections", params={"min_risk": 60})
    assert response.status_code == 200
    assert len(response.json()["detections"]) == 1


def test_detection_detail_includes_scene_detector_review_and_evidence(client, batch):
    client.post("/api/v1/detections/bulk", json=batch)
    detection_id = batch["detections"][0]["detection_id"]
    response = client.get(f"/api/v1/detections/{detection_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["scene"]["scene_id"] == batch["scene"]["scene_id"]
    assert body["detector_info"]["name"] == batch["detector"]["name"]
    assert body["review_explanation"]["score"] == body["review_priority_score"]
    assert body["evidence"] is None


def test_missing_detection_returns_consistent_404(client):
    response = client.get("/api/v1/detections/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_summary_is_calculated_from_stored_records(client, batch):
    client.post("/api/v1/detections/bulk", json=batch)
    summary = client.get("/api/v1/metrics/summary").json()
    assert summary["total_detections"] == 3
    assert summary["ais_matched_count"] == 1
    assert summary["unmatched_candidate_count"] == 1
    assert summary["ais_unavailable_count"] == 1
    assert summary["review_required_count"] == 1
    assert summary["average_detector_confidence"] is not None
    assert summary["observations_by_provenance"]["SYNTHETIC"] == 3


def test_detection_ids_must_be_unique_across_batches(client, batch):
    assert client.post("/api/v1/detections/bulk", json=batch).status_code == 201
    again = deepcopy(batch)
    again["batch_id"] = "another-batch-same-detection-id"
    response = client.post("/api/v1/detections/bulk", json=again)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DETECTION_ID_CONFLICT"


def test_detection_list_filters_by_scene_data_provenance(client, batch):
    client.post("/api/v1/detections/bulk", json=batch)

    synthetic = client.get("/api/v1/detections", params={"data_provenance": "SYNTHETIC"})
    real = client.get("/api/v1/detections", params={"data_provenance": "REAL"})
    unknown = client.get("/api/v1/detections", params={"data_provenance": "UNKNOWN"})

    assert synthetic.status_code == 200
    assert synthetic.json()["count"] == 3
    assert real.status_code == 200
    assert real.json()["count"] == 0
    assert unknown.status_code == 200
    assert unknown.json()["count"] == 0
