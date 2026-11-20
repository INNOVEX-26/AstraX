from __future__ import annotations

import json
import zipfile
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from person1_app.cli import main
from person1_app.ingest import inspect_satellite_input, scan_satellite_inputs
from person1_app.raster import create_preview, inspect_raster
from person1_app.snap import build_grd_preprocessing_graph, find_gpt, run_snap_preprocessing


PRODUCT_NAME = "S1A_IW_GRDH_1SDV_20261119T041234_20261119T041259_000001_000001_TEST.SAFE"


def create_test_geotiff(path: Path, width: int = 128, height: int = 96) -> Path:
    data = np.arange(width * height, dtype=np.uint16).reshape(height, width)
    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 2,
        "dtype": "uint16",
        "crs": "EPSG:32644",
        "transform": from_origin(400000, 1450000, 20, 20),
        "nodata": 0,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
        dst.write((data * 2).astype(np.uint16), 2)
    return path


def create_safe(path: Path) -> Path:
    safe = path / PRODUCT_NAME
    safe.mkdir(parents=True)
    (safe / "manifest.safe").write_text("<xfdu></xfdu>", encoding="utf-8")
    return safe


def test_identify_valid_safe_directory(tmp_path: Path) -> None:
    safe = create_safe(tmp_path)
    info = inspect_satellite_input(safe)
    assert info.valid is True
    assert info.kind == "sentinel1_safe"
    assert info.mission == "S1A"
    assert info.acquisition_start_utc == "20261119T041234"


def test_identify_safe_missing_manifest(tmp_path: Path) -> None:
    safe = tmp_path / PRODUCT_NAME
    safe.mkdir()
    info = inspect_satellite_input(safe)
    assert info.valid is False
    assert any("manifest.safe" in note for note in info.notes)


def test_identify_valid_safe_zip(tmp_path: Path) -> None:
    archive_path = tmp_path / PRODUCT_NAME.replace(".SAFE", ".zip")
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(PRODUCT_NAME + "/manifest.safe", "<xfdu></xfdu>")
        archive.writestr(PRODUCT_NAME + "/measurement/test.tiff", "placeholder")
    info = inspect_satellite_input(archive_path)
    assert info.valid is True
    assert info.kind == "sentinel1_zip"
    assert info.manifest_member == PRODUCT_NAME + "/manifest.safe"


def test_scan_does_not_duplicate_internal_safe_tiffs(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    safe = create_safe(raw)
    (safe / "measurement").mkdir()
    create_test_geotiff(safe / "measurement" / "internal.tif")
    create_test_geotiff(raw / "external.tif")
    results = scan_satellite_inputs(raw)
    kinds = [Path(item.path).name for item in results]
    assert PRODUCT_NAME in kinds
    assert "external.tif" in kinds
    assert "internal.tif" not in kinds


def test_inspect_raster_reports_georeferencing_and_stats(tmp_path: Path) -> None:
    raster = create_test_geotiff(tmp_path / "sample.tif")
    report = inspect_raster(raster)
    assert report["width"] == 128
    assert report["height"] == 96
    assert report["band_count"] == 2
    assert report["crs"] == "EPSG:32644"
    assert report["is_georeferenced"] is True
    assert report["band_statistics_sampled"][0]["valid_sample_count"] > 0


def test_create_preview_is_non_destructive(tmp_path: Path) -> None:
    raster = create_test_geotiff(tmp_path / "sample.tif")
    original_size = raster.stat().st_size
    output = tmp_path / "preview.png"
    result = create_preview(raster, output, band=1, max_side=64)
    assert output.is_file()
    assert result["width"] <= 64 and result["height"] <= 64
    assert result["original_unchanged"] is True
    assert raster.stat().st_size == original_size


def test_preview_rejects_nonexistent_band(tmp_path: Path) -> None:
    raster = create_test_geotiff(tmp_path / "sample.tif")
    with pytest.raises(ValueError, match="Band must be"):
        create_preview(raster, tmp_path / "bad.png", band=3)


def test_snap_graph_contains_required_processing_order(tmp_path: Path) -> None:
    source = tmp_path / PRODUCT_NAME
    source.mkdir()
    output = tmp_path / "processed.tif"
    graph = build_grd_preprocessing_graph(source, output)
    root = graph.getroot()
    nodes = root.findall("node")
    ids = [node.attrib["id"] for node in nodes]
    assert ids == [
        "Read", "Apply-Orbit-File", "ThermalNoiseRemoval", "Remove-GRD-Border-Noise",
        "Calibration", "Terrain-Correction", "Write",
    ]
    xml_text = __import__("xml.etree.ElementTree", fromlist=["tostring"]).tostring(root, encoding="unicode")
    assert "Sigma" not in xml_text or "outputSigmaBand" in xml_text
    assert "nodataValueAtSea" in xml_text and "false" in xml_text
    assert "GeoTIFF" in xml_text


def test_snap_graph_rejects_invalid_polarization(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="polarizations"):
        build_grd_preprocessing_graph(tmp_path / "in.SAFE", tmp_path / "out.tif", polarizations=("XX",))


def test_find_gpt_requires_existing_explicit_path(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="not found"):
        find_gpt(tmp_path / "missing-gpt.exe")


def test_snap_runner_uses_gpt_and_checks_created_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    safe = create_safe(tmp_path)
    fake_gpt = tmp_path / "gpt.exe"
    fake_gpt.write_text("fake executable placeholder", encoding="utf-8")
    output = tmp_path / "processed.tif"

    def fake_run(command, capture_output, text, timeout, check):
        assert command[0] == str(fake_gpt)
        assert Path(command[1]).is_file()
        output.write_bytes(b"fake-geotiff-output")
        return Mock(returncode=0, stdout="SNAP fake success", stderr="")

    monkeypatch.setattr("person1_app.snap.subprocess.run", fake_run)
    result = run_snap_preprocessing(safe, output, gpt_path=fake_gpt)
    assert result.return_code == 0
    assert output.is_file()
    assert Path(result.graph_path).is_file()
    assert Path(result.log_path).is_file()


def test_snap_runner_rejects_invalid_input(tmp_path: Path) -> None:
    invalid = tmp_path / "not-a-product.zip"
    invalid.write_text("not a zip", encoding="utf-8")
    with pytest.raises(ValueError, match="requires a valid Sentinel-1"):
        run_snap_preprocessing(invalid, tmp_path / "out.tif", gpt_path=tmp_path / "gpt.exe")


def test_cli_scan_writes_machine_readable_inventory(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    create_safe(raw)
    report = tmp_path / "reports" / "inventory.json"
    exit_code = main(["scan", "--input-dir", str(raw), "--report", str(report)])
    assert exit_code == 0
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["count"] == 1
    assert saved["items"][0]["kind"] == "sentinel1_safe"
