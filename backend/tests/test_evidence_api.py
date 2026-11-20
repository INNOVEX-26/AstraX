import base64


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/"
    "n6kAAAAASUVORK5CYII="
)


def upload(client, detection_id, scene_id, content=PNG, content_type="image/png", name="crop.png"):
    return client.post(
        "/api/v1/evidence",
        data={"detection_id": detection_id, "source_scene_id": scene_id, "data_provenance": "SYNTHETIC"},
        files={"file": (name, content, content_type)},
    )


def test_png_upload_metadata_content_and_retry_idempotency(client, batch, monkeypatch, tmp_path):
    import app.api.evidence as evidence_api

    monkeypatch.setattr(evidence_api, "EVIDENCE_DIR", tmp_path / "private-evidence")
    detection_id = batch["detections"][0]["detection_id"]
    scene_id = batch["scene"]["scene_id"]
    first = upload(client, detection_id, scene_id)
    assert first.status_code == 200, first.text
    metadata = first.json()
    assert metadata["data_provenance"] == "SYNTHETIC"
    assert metadata["content_url"].endswith(f"/{metadata['evidence_id']}/content")
    retry = upload(client, detection_id, scene_id)
    assert retry.json()["evidence_id"] == metadata["evidence_id"]

    batch["detections"][0]["evidence_id"] = metadata["evidence_id"]
    accepted = client.post("/api/v1/detections/bulk", json=batch)
    assert accepted.status_code == 201, accepted.text
    detail = client.get(f"/api/v1/detections/{detection_id}").json()
    assert detail["evidence"]["evidence_id"] == metadata["evidence_id"]
    content = client.get(metadata["content_url"])
    assert content.status_code == 200
    assert content.headers["content-type"].startswith("image/png")
    assert content.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert content.headers["x-data-provenance"] == "SYNTHETIC"


def test_invalid_signature_and_wrong_mime_are_rejected(client, batch):
    det = batch["detections"][0]["detection_id"]
    scene = batch["scene"]["scene_id"]
    invalid = upload(client, det, scene, b"not a png")
    assert invalid.status_code == 415
    wrong_mime = upload(client, det, scene, PNG, "application/octet-stream")
    assert wrong_mime.status_code == 415


def test_oversized_evidence_is_rejected(client, batch, monkeypatch, tmp_path):
    import app.api.evidence as evidence_api

    monkeypatch.setattr(evidence_api, "EVIDENCE_DIR", tmp_path / "private-evidence")
    monkeypatch.setattr(evidence_api, "MAX_EVIDENCE_BYTES", 8)
    response = upload(client, batch["detections"][0]["detection_id"], batch["scene"]["scene_id"], PNG)
    assert response.status_code == 413


def test_batch_cannot_reference_missing_evidence(client, batch):
    batch["detections"][0]["evidence_id"] = "a" * 32
    response = client.post("/api/v1/detections/bulk", json=batch)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "EVIDENCE_NOT_FOUND"


def test_missing_evidence_get_is_consistent_404(client):
    response = client.get(f"/api/v1/evidence/{'a' * 32}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
