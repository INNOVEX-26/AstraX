"""Synthetic-only satellite-to-API integration contract test."""

import importlib
import json
import sys
import urllib.error
from io import BytesIO
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from app.api import evidence as evidence_api


def test_synthetic_raster_to_detection_evidence_backend_and_frontend_contract(tmp_path, client, monkeypatch):
    project_root = Path(__file__).resolve().parents[2]
    person1_root = project_root / "person1_satellite_app"
    if str(person1_root) not in sys.path:
        sys.path.insert(0, str(person1_root))
    from person1_app.cfar import CFARConfig
    from person1_app.detection import detect_raster
    from person1_app.integration import export_batch, send_batch
    from person1_app.review import create_review_overlay

    monkeypatch.setattr(evidence_api, "EVIDENCE_DIR", tmp_path / "private-evidence")
    raster_path = tmp_path / "SYNTHETIC-E2E.tif"
    batch_path = tmp_path / "batch.json"
    report_path = tmp_path / "candidates.json"
    overlay_path = tmp_path / "review.png"
    crops = tmp_path / "crops"

    # Deterministic toy raster: flat background plus one bright synthetic return.
    raster = np.ones((128, 128), dtype=np.float32)
    raster[61:66, 62:67] = 15.0
    with rasterio.open(
        raster_path, "w", driver="GTiff", width=128, height=128, count=1,
        dtype="float32", crs="EPSG:4326", transform=from_origin(80.0, 14.0, 0.0001, 0.0001),
    ) as target:
        target.write(raster, 1)
        target.update_tags(acquisition_time_utc="2026-11-20T04:30:00Z")

    report = detect_raster(
        raster_path, report_path, tile_size=64, overlap=16,
        cfar_config=CFARConfig(
            guard_radius=1, training_radius=4, probability_false_alarm=0.05,
            input_scale="linear", min_peak_to_background=2.0,
        ),
    )
    assert report["detection_count"] >= 1
    overlay = create_review_overlay(raster_path, report_path, overlay_path, crops_dir=crops)
    assert overlay["evidence_crops_written"] >= 1
    assert all(path.suffix.lower() == ".png" for path in crops.glob("*.png"))

    reviewed = json.loads(report_path.read_text(encoding="utf-8"))
    for detection in reviewed["detections"]:
        detection["evidence_png_path"] = str(crops / f"{detection['detection_id']}.png")
    batch = export_batch(
        reviewed, batch_path,
        scene_metadata={
            "scene_id": "SYNTHETIC-E2E", "platform": "SYNTHETIC_FIXTURE",
            "product_type": "TEST_RASTER", "data_provenance": "SYNTHETIC",
            "batch_id": "synthetic-e2e-batch",
        },
        provenance="SYNTHETIC", evidence_dir=crops,
    )
    assert batch["detections"]
    assert batch["scene"]["data_provenance"] == "SYNTHETIC"

    class Response:
        def __init__(self, status, body):
            self.status = status
            self._body = body
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return self._body

    def urlopen(request, timeout):
        response = client.request(
            request.get_method(), request.full_url.replace("http://testserver", ""),
            content=request.data, headers=dict(request.header_items()),
        )
        if response.status_code >= 400:
            raise urllib.error.HTTPError(
                request.full_url, response.status_code, response.text,
                response.headers, BytesIO(response.content),
            )
        return Response(response.status_code, response.content)

    connector = importlib.import_module("person1_app.integration")
    monkeypatch.setattr(connector.urllib.request, "urlopen", urlopen)
    sent = send_batch(batch_path, "http://testserver", pending_dir=tmp_path / "pending")
    assert sent["status"] == "sent"
    sent_batch = json.loads(batch_path.read_text(encoding="utf-8"))
    detection_id = sent_batch["detections"][0]["detection_id"]
    evidence_id = sent_batch["detections"][0]["evidence_id"]
    assert evidence_id

    listed = client.get("/api/v1/detections", params={"batch_id": "synthetic-e2e-batch", "limit": 10})
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == len(sent_batch["detections"])
    assert body["detections"][0]["scene_data_provenance"] == "SYNTHETIC"
    assert body["detections"][0]["ais_status"] == "AIS_DATA_UNAVAILABLE"

    detail = client.get(f"/api/v1/detections/{detection_id}")
    assert detail.status_code == 200
    assert detail.json()["review_explanation"]["interpretation"].startswith("Review-priority")
    assert detail.json()["evidence"]["evidence_id"] == evidence_id

    evidence_meta = client.get(f"/api/v1/evidence/{evidence_id}")
    evidence_content = client.get(f"/api/v1/evidence/{evidence_id}/content")
    assert evidence_meta.status_code == 200
    assert evidence_meta.json()["data_provenance"] == "SYNTHETIC"
    assert evidence_content.status_code == 200
    assert evidence_content.content.startswith(b"\x89PNG\r\n\x1a\n")

    summary = client.get("/api/v1/metrics/summary").json()
    assert summary["observations_by_provenance"]["SYNTHETIC"] == len(sent_batch["detections"])
    assert summary["ais_unavailable_count"] == len(sent_batch["detections"])
