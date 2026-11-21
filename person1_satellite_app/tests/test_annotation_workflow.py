from __future__ import annotations

import json

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_origin

from scripts.create_annotation_package import main as create_annotation_package


def test_annotation_package_is_stratified_unlabelled_and_band_aware(tmp_path, monkeypatch):
    raster = tmp_path / "S1D_IW_20261028T003108.tif"
    with rasterio.open(raster, "w", driver="GTiff", width=20, height=20, count=2,
                       dtype="float32", crs="EPSG:32644", transform=from_origin(400000, 1500000, 10, 10)) as ds:
        ds.write(np.ones((20, 20), dtype=np.float32), 1)
        ds.write(np.full((20, 20), 2, dtype=np.float32), 2)
    records = {}
    for pol, detection_id, classification in (("VV", "DET-VV-1", "OPEN_WATER"),
                                               ("VH", "DET-VH-1", "SHORELINE_ZONE")):
        records[pol] = {"detection_id": detection_id, "latitude": 13.0, "longitude": 80.0,
                        "center_pixel": [10, 10], "bbox_px": [9, 9, 12, 12],
                        "confidence": 0.8, "detector_details": {"pixel_count": 3, "peak_to_background": 6.0},
                        "coastal_screening": {"classification": classification, "distance_to_coastline_m": 500.0}}
        evidence_dir = tmp_path / f"evidence_{pol.lower()}"
        evidence_dir.mkdir(exist_ok=True)
        Image.new("RGB", (12, 12), (90, 90, 90)).save(evidence_dir / f"{detection_id}.png")

    paths = {}
    for pol in ("VV", "VH"):
        screen = tmp_path / f"{pol.lower()}_screened.json"
        ranked = tmp_path / f"{pol.lower()}_ranked.json"
        screen.write_text(json.dumps({"band": 1 if pol == "VV" else 2, "detections": [records[pol]]}), encoding="utf-8")
        assessment = {"review_score": 60.5, "review_priority": "MEDIUM", "reasons": ["small-component"]}
        ranked.write_text(json.dumps({"review": {"detections": [{"detection_id": records[pol]["detection_id"],
                                                                    "review_assessment": assessment}]}}), encoding="utf-8")
        paths[f"{pol.lower()}_screened"] = screen
        paths[f"{pol.lower()}_ranked"] = ranked
    associations = tmp_path / "associations.json"
    associations.write_text(json.dumps({"associations": [], "vv_only": [records["VV"]], "vh_only": [records["VH"]]}), encoding="utf-8")
    metadata = tmp_path / "scene.json"
    metadata.write_text(json.dumps({"product_name": "S1D_IW_20261028T003108"}), encoding="utf-8")
    output = tmp_path / "annotation_package"
    monkeypatch.setattr("sys.argv", ["create_annotation_package",
        "--raster", str(raster), "--vv", str(paths["vv_screened"]), "--vh", str(paths["vh_screened"]),
        "--vv-ranked", str(paths["vv_ranked"]), "--vh-ranked", str(paths["vh_ranked"]),
        "--associations-20m", str(associations), "--scene-metadata", str(metadata), "--output-dir", str(output)])

    assert create_annotation_package() == 0
    manifest = json.loads((output / "annotation_manifest.json").read_text(encoding="utf-8"))
    assert manifest["ground_truth_complete"] is False
    assert manifest["acquisition_time_utc"] == "2026-10-28T00:31:08Z"
    assert {record["polarization"] for record in manifest["records"]} == {"VV", "VH"}
    assert {record["land_shoreline_status"] for record in manifest["records"]} == {"OPEN_WATER", "SHORELINE_ZONE"}
    assert all(record["human_label"] is None and record["system_prediction"] is True for record in manifest["records"])
    assert all((output / record["full_scene_context_crop"]).is_file() for record in manifest["records"])
    assert (output / "index.html").is_file()
