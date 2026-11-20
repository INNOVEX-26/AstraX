import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin
from rasterio.warp import transform_bounds

from person1_app.scene_validation import validate_scene, save_scene_validation_report
from person1_app.snap import processing_receipt_path


def _write_tif(path: Path, *, crs="EPSG:32644", dtype="float32", all_nodata=False):
    data = np.random.default_rng(42).uniform(0.01, 0.8, size=(128, 160)).astype(dtype)
    if all_nodata:
        data[:] = -9999
    transform = from_origin(500000, 1500000, 20, 20)
    profile = {
        "driver": "GTiff", "height": 128, "width": 160, "count": 1,
        "dtype": dtype, "crs": crs, "transform": transform,
    }
    if all_nodata:
        profile["nodata"] = -9999
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(data, 1)
    return transform


def _write_metadata(path: Path, raster: Path):
    with rasterio.open(raster) as ds:
        bounds = transform_bounds(ds.crs, "EPSG:4326", *ds.bounds)
    metadata = {
        "scene_id": "S1A_IW_GRDH_1SDV_TEST",
        "platform": "Sentinel-1A",
        "product_type": "IW_GRDH_1S",
        "acquisition_time_utc": "2026-11-20T04:30:00Z",
        "data_provenance": "REAL",
        "crs": "EPSG:32644",
        "footprint_bbox": {
            "min_longitude": bounds[0], "min_latitude": bounds[1],
            "max_longitude": bounds[2], "max_latitude": bounds[3],
        },
    }
    path.write_text(json.dumps(metadata), encoding="utf-8")


def _write_graph(path: Path, output: Path):
    root = ET.Element("graph", {"id": "test"})
    for name in ["Apply-Orbit-File", "ThermalNoiseRemoval", "Remove-GRD-Border-Noise", "Calibration", "Terrain-Correction", "Write"]:
        node = ET.SubElement(root, "node", {"id": name})
        ET.SubElement(node, "operator").text = name
        if name == "Write":
            params = ET.SubElement(node, "parameters")
            ET.SubElement(params, "file").text = str(output.resolve())
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def test_real_scene_metadata_and_snap_graph_audit(tmp_path):
    raster = tmp_path / "S1A_scene_sigma0.tif"
    _write_tif(raster)
    metadata = tmp_path / "scene_metadata.json"
    _write_metadata(metadata, raster)
    graph = tmp_path / "snap_graph.xml"
    _write_graph(graph, raster)
    log = tmp_path / "snap.log"
    log.write_text("Executing processing graph\n....90% done.\n", encoding="utf-8")
    before = raster.read_bytes()

    report = validate_scene(
        raster, metadata, sample_size=64, value_scale="linear",
        snap_graph_path=graph, snap_log_path=log,
    )
    out = save_scene_validation_report(report, tmp_path / "report.json")

    assert out.exists()
    assert report["status"] == "PASS_WITH_WARNINGS"  # REAL is operator-declared, not authenticated.
    assert report["readiness"] == "RASTER_METADATA_VALIDATED_NOT_VESSEL_VALIDATED"
    assert report["raster"]["width"] == 160
    assert report["raster"]["height"] == 128
    assert report["raster"]["crs"] == "EPSG:32644"
    assert report["snap_graph"]["missing_required_operators"] == []
    assert report["snap_graph"]["write_target_matches_raster"] is True
    assert any(c["name"] == "metadata_footprint_overlap" for c in report["checks"])
    assert raster.read_bytes() == before  # validation is non-destructive


def test_missing_crs_fails_geolocation_validation(tmp_path):
    raster = tmp_path / "unreferenced.tif"
    _write_tif(raster, crs=None)
    report = validate_scene(raster, sample_size=64)
    assert report["status"] == "FAILED"
    assert any("no CRS" in item for item in report["errors"])


def test_all_nodata_band_fails(tmp_path):
    raster = tmp_path / "empty.tif"
    _write_tif(raster, all_nodata=True)
    report = validate_scene(raster, sample_size=64)
    assert report["status"] == "FAILED"
    assert any("no valid finite pixels" in item for item in report["errors"])


def test_bad_metadata_footprint_is_reported_without_crashing(tmp_path):
    raster = tmp_path / "scene.tif"
    _write_tif(raster)
    metadata = tmp_path / "metadata.json"
    metadata.write_text(json.dumps({
        "data_provenance": "SYNTHETIC",
        "acquisition_time_utc": "not-a-date",
        "footprint_bbox": {"min_longitude": 999},
    }), encoding="utf-8")
    report = validate_scene(raster, metadata, sample_size=64)
    assert report["status"] == "PASS_WITH_WARNINGS"
    assert any("footprint_bbox requires numeric" in item for item in report["warnings"])
    assert any("SYNTHETIC" in item for item in report["warnings"])


def test_integer_raster_is_handled(tmp_path):
    raster = tmp_path / "integer.tif"
    _write_tif(raster, dtype="uint16")
    report = validate_scene(raster, sample_size=64)
    assert report["raster"]["valid_sample_count"] > 0


def test_failed_snap_receipt_rejects_readable_partial_raster(tmp_path):
    raster = tmp_path / "partial.tif"
    _write_tif(raster)
    receipt = processing_receipt_path(raster)
    receipt.write_text(json.dumps({
        "schema_version": "1.0",
        "completion_state": "FAILED",
        "return_code": 1,
        "output_path": str(raster.resolve()),
    }), encoding="utf-8")

    report = validate_scene(raster, sample_size=64)

    assert report["status"] == "FAILED"
    assert any("completion validation failed" in error for error in report["errors"])
    assert any("not complete" in error for error in report["errors"])


def test_incomplete_snap_log_is_rejected(tmp_path):
    raster = tmp_path / "partial.tif"
    _write_tif(raster)
    log = tmp_path / "snap.log"
    log.write_text("Executing processing graph\n....20%..\n", encoding="utf-8")

    report = validate_scene(raster, sample_size=64, snap_log_path=log)

    assert report["status"] == "FAILED"
    assert any("log is incomplete" in error for error in report["errors"])
