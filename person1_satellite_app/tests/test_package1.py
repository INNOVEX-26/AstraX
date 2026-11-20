from __future__ import annotations

import os
import signal
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from person1_app.cli import build_parser, main
from person1_app.ingest import inspect_satellite_input, scan_satellite_inputs
from person1_app.raster import create_preview, inspect_raster
from person1_app.snap import (
    SnapInterruptedError,
    assert_snap_output_complete,
    build_grd_preprocessing_graph,
    find_gpt,
    load_snap_resource_config,
    processing_receipt_path,
    run_snap_preprocessing,
)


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
    graph = build_grd_preprocessing_graph(source, output, target_crs="EPSG:32644")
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


def _write_bigtiff(path: Path, *, width=32, height=24, count=2, crs="EPSG:32644", pixel_size=20):
    data = np.arange(width * height, dtype=np.float32).reshape(height, width) + 1
    with rasterio.open(
        path, "w", driver="GTiff", width=width, height=height, count=count,
        dtype="float32", crs=crs, transform=from_origin(400000, 1450000, pixel_size, pixel_size),
        BIGTIFF="YES", tiled=True, blockxsize=16, blockysize=16,
    ) as dst:
        for band in range(1, count + 1):
            dst.write(data, band)
    return path


class _FakeGptProcess:
    def __init__(self, return_code=0, interrupt=False):
        self.returncode = None if interrupt else return_code
        self.interrupt = interrupt
        self.interrupted_once = False

    def wait(self, timeout=None):
        if self.interrupt and not self.interrupted_once:
            self.interrupted_once = True
            raise KeyboardInterrupt()
        return self.returncode

    def poll(self):
        return self.returncode

    def send_signal(self, _signal):
        self.returncode = 130

    def terminate(self):
        self.returncode = -signal.SIGTERM

    def kill(self):
        self.returncode = 1


def _run_fake_snap(tmp_path, monkeypatch, *, output_kind="valid", return_code=0,
                   log_text="Executing graph\n....90% done.\nINFO: BigTIFF writer finalized output\n", interrupt=False):
    safe = create_safe(tmp_path)
    fake_gpt = tmp_path / "gpt.exe"
    fake_gpt.write_text("fake executable placeholder", encoding="utf-8")
    output = tmp_path / "processed.tif"
    process = _FakeGptProcess(return_code, interrupt)
    captured = {}

    def fake_popen(command, *, stdout, stderr, env, **kwargs):
        assert command[0] == str(fake_gpt)
        assert Path(command[1]).is_file()
        captured["command"] = command
        captured["env"] = env
        captured["kwargs"] = kwargs
        if output_kind == "valid":
            _write_bigtiff(output)
        elif output_kind == "empty":
            output.write_bytes(b"")
        elif output_kind == "corrupt":
            output.write_bytes(b"not a TIFF")
        elif output_kind == "wrong_bands":
            _write_bigtiff(output, count=1)
        elif output_kind == "wrong_crs":
            _write_bigtiff(output, crs="EPSG:4326")
        elif output_kind == "wrong_transform":
            _write_bigtiff(output, pixel_size=10)
        elif output_kind == "classic_tiff":
            with rasterio.open(output, "w", driver="GTiff", width=32, height=24, count=2,
                               dtype="float32", crs="EPSG:32644",
                               transform=from_origin(400000, 1450000, 20, 20), BIGTIFF="NO") as dst:
                dst.write(np.ones((24, 32), dtype=np.float32), 1)
                dst.write(np.ones((24, 32), dtype=np.float32), 2)
        stdout.write(log_text.encode("utf-8"))
        stdout.flush()
        return process

    monkeypatch.setattr("person1_app.snap.subprocess.Popen", fake_popen)
    result = run_snap_preprocessing(safe, output, gpt_path=fake_gpt, target_crs="EPSG:32644")
    return safe, output, result, captured


def test_snap_runner_uses_configured_resources_and_records_completion(tmp_path, monkeypatch):
    _, output, result, captured = _run_fake_snap(tmp_path, monkeypatch)
    assert result.return_code == 0
    assert result.completion_state == "COMPLETED"
    assert result.duration_seconds >= 0
    assert output.is_file()
    assert Path(result.graph_path).is_file()
    assert Path(result.log_path).is_file()
    assert Path(result.receipt_path).is_file()
    assert "-q" in captured["command"] and captured["command"][captured["command"].index("-q") + 1] == "2"
    assert "-c" in captured["command"] and captured["command"][captured["command"].index("-c") + 1] == "256M"
    assert "-x" in captured["command"]
    assert captured["env"]["_JAVA_OPTIONS"].endswith("-Xmx8G")
    receipt = json.loads(Path(result.receipt_path).read_text(encoding="utf-8"))
    assert receipt["return_code"] == 0
    assert receipt["resource_config"]["java_max_heap"] == "8G"
    assert receipt["resource_config"]["gpt_parallelism"] == 2
    assert receipt["resource_config"]["tile_cache"] == "256M"
    assert receipt["output_validation"]["fully_read_by_windows"] is True
    assert assert_snap_output_complete(output)["completion_state"] == "COMPLETED"
    assert "....90% done." in Path(result.log_path).read_text(encoding="utf-8")
    from person1_app.scene_validation import validate_scene
    assert validate_scene(output, sample_size=32)["snap_processing"]["completion_state"] == "COMPLETED"


def test_completed_legacy_log_marker_allows_trailing_diagnostics(tmp_path):
    raster = tmp_path / "legacy.tif"
    log = tmp_path / "legacy_snap.log"
    log.write_text(
        "Executing processing graph\n....90% done.\n"
        "INFO: BigTIFF writer finalized output\n",
        encoding="utf-8",
    )
    assert assert_snap_output_complete(raster) is None


def test_snap_resource_configuration_supports_toml_and_cli_overrides(tmp_path):
    config_path = tmp_path / "astrax.toml"
    config_path.write_text(
        "[tool.astrax.snap]\njava_heap_limit='6G'\nparallelism=3\ntile_cache='128M'\nclear_cache=false\n",
        encoding="utf-8",
    )
    configured = load_snap_resource_config(config_path)
    overridden = load_snap_resource_config(config_path, parallelism=1, tile_cache="64M", clear_cache=True)
    assert configured.java_heap_limit == "6G"
    assert configured.parallelism == 3 and configured.tile_cache == "128M"
    assert configured.clear_cache is False
    assert overridden.parallelism == 1 and overridden.tile_cache == "64M"
    assert overridden.clear_cache is True


def test_snap_cli_exposes_resource_and_receipt_options():
    args = build_parser().parse_args([
        "snap-process", "--input", "scene.zip", "--parallelism", "1",
        "--tile-cache", "64M", "--no-clear-cache", "--snap-config", "astrax.toml",
    ])
    assert args.parallelism == 1
    assert args.tile_cache == "64M"
    assert args.clear_cache is False
    assert str(args.snap_config) == "astrax.toml"

    validation = build_parser().parse_args([
        "validate-scene", "--input", "scene.tif", "--snap-receipt", "scene.tif.processing.json",
    ])
    assert str(validation.snap_receipt) == "scene.tif.processing.json"


def test_snap_runner_rejects_nonzero_exit_and_detection_blocks_partial_output(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="exit code 1"):
        _run_fake_snap(tmp_path, monkeypatch, return_code=1, log_text="....20%..\n")
    output = tmp_path / "processed.tif"
    receipt = json.loads(processing_receipt_path(output).read_text(encoding="utf-8"))
    assert receipt["completion_state"] == "FAILED"
    assert receipt["return_code"] == 1
    with pytest.raises(RuntimeError, match="not complete"):
        assert_snap_output_complete(output)


def test_snap_runner_records_interrupted_processing(tmp_path, monkeypatch):
    with pytest.raises(SnapInterruptedError):
        _run_fake_snap(tmp_path, monkeypatch, interrupt=True, log_text="....20%..\n")
    receipt = json.loads(processing_receipt_path(tmp_path / "processed.tif").read_text(encoding="utf-8"))
    assert receipt["completion_state"] == "INTERRUPTED"
    expected_return_code = 130 if os.name == "nt" else -signal.SIGTERM
    assert receipt["return_code"] == expected_return_code
    assert receipt["finished_at_utc"]
    assert receipt["duration_seconds"] >= 0


@pytest.mark.parametrize(
    "output_kind,log_text,message",
    [
        ("missing", "....90% done.\n", "missing"),
        ("empty", "....90% done.\n", "empty"),
        ("corrupt", "....90% done.\n", "BigTIFF"),
        ("valid", "....20%..\n", "completion marker"),
        ("wrong_bands", "....90% done.\n", "expected 2"),
        ("wrong_crs", "....90% done.\n", "CRS"),
        ("wrong_transform", "....90% done.\n", "pixel spacing"),
        ("classic_tiff", "....90% done.\n", "BigTIFF"),
    ],
)
def test_snap_runner_rejects_invalid_or_incomplete_outputs(tmp_path, monkeypatch, output_kind, log_text, message):
    with pytest.raises(RuntimeError, match=message):
        _run_fake_snap(tmp_path, monkeypatch, output_kind=output_kind, log_text=log_text)
    receipt = json.loads(processing_receipt_path(tmp_path / "processed.tif").read_text(encoding="utf-8"))
    assert receipt["completion_state"] == "FAILED"
    assert receipt["return_code"] == 0


def test_snap_runner_refuses_to_overwrite_existing_output(tmp_path, monkeypatch):
    safe = create_safe(tmp_path)
    output = tmp_path / "processed.tif"
    output.write_bytes(b"existing-user-output")
    fake_gpt = tmp_path / "gpt.exe"
    fake_gpt.write_text("fake executable placeholder", encoding="utf-8")
    before = output.read_bytes()
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        run_snap_preprocessing(safe, output, gpt_path=fake_gpt, target_crs="EPSG:32644")
    assert output.read_bytes() == before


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
