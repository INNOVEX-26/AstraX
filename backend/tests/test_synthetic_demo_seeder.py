from __future__ import annotations

from datetime import datetime
import json

from app.services.ais_matcher import AIS_DATA_UNAVAILABLE, AIS_MATCHED, UNMATCHED_CANDIDATE, match_detection
from app.services.ais_store import load_ais_store
from scripts.seed_synthetic_demo import BACKEND_ROOT, SCENES, generate_assets
from app.api import demo as demo_api


def test_live_demo_seeder_generates_pngs_and_all_ais_states(tmp_path):
    output = tmp_path / "generated_demo"
    manifest = generate_assets(output)

    assert manifest["data_provenance"] == "SYNTHETIC"
    assert manifest["scene_count"] == 3
    assert manifest["candidate_count"] == 10
    previews = list((output / "previews").glob("*.png"))
    evidence = list((output / "evidence").glob("*.png"))
    assert len(previews) == 3
    assert len(evidence) == 10
    assert all(path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for path in previews + evidence)

    ais = load_ais_store(
        BACKEND_ROOT / "data" / "demo_ais.csv",
        BACKEND_ROOT / "data" / "demo_ais_coverage.json",
    )
    assert ais.provenance == "SYNTHETIC"
    assert ais.csv_report.rows_loaded == 8

    statuses = set()
    for scene in SCENES:
        acquired = datetime.fromisoformat(scene["acquisition_time_utc"].replace("Z", "+00:00"))
        for candidate in scene["detections"]:
            result = match_detection(
                candidate["latitude"], candidate["longitude"], acquired, ais
            )
            statuses.add(result.status)

    assert statuses == {AIS_MATCHED, UNMATCHED_CANDIDATE, AIS_DATA_UNAVAILABLE}

    catalog = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert catalog["generated_assets_are_real_satellite_data"] is False
    assert catalog["generated_assets_are_real_vessel_observations"] is False


def test_generated_scene_preview_endpoint_is_restricted_and_serves_png(client, tmp_path, monkeypatch):
    preview_dir = tmp_path / "previews"
    preview_dir.mkdir()
    preview_path = preview_dir / "GN-SYNTH-CHENNAI-20261122-A.png"
    preview_path.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
    monkeypatch.setattr(demo_api, "PREVIEW_DIR", preview_dir)

    response = client.get("/api/v1/demo/scenes/GN-SYNTH-CHENNAI-20261122-A/preview")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-data-provenance"] == "SYNTHETIC"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")

    assert client.get("/api/v1/demo/scenes/../../secret/preview").status_code == 404
    assert client.get("/api/v1/demo/scenes/GN-SYNTH-MISSING/preview").status_code == 404
