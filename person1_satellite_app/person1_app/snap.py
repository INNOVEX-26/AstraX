from __future__ import annotations

import shutil
import json
import math
import os
import re
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence
import tomllib

import numpy as np
import rasterio
from pyproj import CRS

from .ingest import inspect_satellite_input
from .geo import geographic_center, local_utm_crs


@dataclass(frozen=True)
class SnapRunResult:
    input_path: str
    output_path: str
    graph_path: str
    command: tuple[str, ...]
    return_code: int
    log_path: str
    completion_state: str
    duration_seconds: float
    receipt_path: str
    resource_config: dict[str, Any]


def _resolve_target_crs(input_path: str | Path, target_crs: str | None) -> str:
    if target_crs:
        return CRS.from_user_input(target_crs).to_string()
    # Scene metadata is the source of the default; do not guess from a developer's
    # location, file name, or output raster. ROI runs already pass their planned CRS.
    from .roi import inspect_sentinel_scene

    scene = inspect_sentinel_scene(input_path)
    center_lon, center_lat = geographic_center(scene.footprint_wgs84)
    return local_utm_crs(center_lon, center_lat).to_string()


@dataclass(frozen=True)
class SnapResourceConfig:
    java_heap_limit: str = "8G"
    parallelism: int = 2
    tile_cache: str = "256M"
    clear_cache: bool = True
    config_path: str | None = None

    def as_dict(self, installed_heap: str | None = None) -> dict[str, Any]:
        return {
            "java_max_heap": self.java_heap_limit,
            "java_heap_scope": "Java heap only; total process and operating-system memory can be higher",
            "java_heap_override": "_JAVA_OPTIONS (process-scoped)",
            "installed_gpt_vmoptions_heap": installed_heap,
            "gpt_parallelism": self.parallelism,
            "tile_cache": self.tile_cache,
            "clear_cache_each_row": self.clear_cache,
            "tile_dimensions": [512, 512],
            "tile_dimensions_source": "SNAP installation default; AstraX does not override tile geometry",
            "config_path": self.config_path,
        }


class SnapInterruptedError(RuntimeError):
    """Raised after an interrupted SNAP run has been recorded in its receipt."""


def processing_receipt_path(raster_path: str | Path) -> Path:
    raster = Path(raster_path).expanduser().resolve()
    return raster.with_name(raster.name + ".processing.json")


def _parse_size(value: str, name: str) -> int:
    match = re.fullmatch(r"\s*(\d+)\s*([KMG]?)\s*", str(value), re.IGNORECASE)
    if not match:
        raise ValueError(f"{name} must be a positive byte count with optional K, M, or G suffix")
    number = int(match.group(1))
    multiplier = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3}[match.group(2).upper()]
    return number * multiplier


def load_snap_resource_config(
    config_path: str | Path | None = None,
    *,
    parallelism: int | None = None,
    tile_cache: str | None = None,
    clear_cache: bool | None = None,
) -> SnapResourceConfig:
    """Load SNAP resource controls from [tool.astrax.snap] plus CLI overrides."""
    path = Path(config_path).expanduser().resolve() if config_path else Path(__file__).resolve().parent.parent / "pyproject.toml"
    values: dict[str, Any] = {}
    if path.is_file():
        try:
            with path.open("rb") as stream:
                document = tomllib.load(stream)
            values = document.get("tool", {}).get("astrax", {}).get("snap", {})
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ValueError(f"Unable to load SNAP resource configuration from {path}: {exc}") from exc
        if not isinstance(values, dict):
            raise ValueError("[tool.astrax.snap] must be a TOML table")
    elif config_path is not None:
        raise FileNotFoundError(f"SNAP resource configuration does not exist: {path}")

    config = SnapResourceConfig(
        java_heap_limit=str(values.get("java_heap_limit", "8G")).strip(),
        parallelism=int(parallelism if parallelism is not None else values.get("parallelism", 2)),
        tile_cache=str(tile_cache if tile_cache is not None else values.get("tile_cache", "256M")).strip(),
        clear_cache=bool(clear_cache if clear_cache is not None else values.get("clear_cache", True)),
        config_path=str(path) if path.is_file() else None,
    )
    heap_bytes = _parse_size(config.java_heap_limit, "java_heap_limit")
    cache_bytes = _parse_size(config.tile_cache, "tile_cache")
    if heap_bytes <= 0:
        raise ValueError("java_heap_limit must be positive")
    if config.parallelism < 1:
        raise ValueError("parallelism must be >= 1")
    if cache_bytes >= heap_bytes:
        raise ValueError("tile_cache must be smaller than java_heap_limit")
    return config


def _installed_heap_limit(executable: str | Path) -> str | None:
    options = Path(executable).resolve().with_name("gpt.vmoptions")
    if not options.is_file():
        return None
    for line in options.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r"\s*-Xmx(\S+)\s*$", line)
        if match:
            return match.group(1)
    return None


def snap_log_has_completion_marker(log_path: str | Path) -> bool:
    path = Path(log_path)
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 65536))
        tail = stream.read().decode("utf-8", errors="replace")
    # GPT can emit ordinary writer diagnostics after its progress line, so the
    # completion marker is not necessarily the final line in the combined log.
    return re.search(r"\b\d+(?:\.\d+)?%\s+done\.", tail, flags=re.IGNORECASE) is not None


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temp_name = stream.name
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def _is_bigtiff(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            header = stream.read(4)
    except OSError:
        return False
    if len(header) != 4 or header[:2] not in {b"II", b"MM"}:
        return False
    byteorder = "little" if header[:2] == b"II" else "big"
    return int.from_bytes(header[2:4], byteorder) == 43


def _inspect_completed_raster(
    raster_path: Path,
    *,
    polarizations: Sequence[str],
    target_crs: str,
    resolution_m: float,
) -> dict[str, Any]:
    if not raster_path.is_file():
        raise RuntimeError(f"SNAP output is missing: {raster_path}")
    if raster_path.stat().st_size <= 0:
        raise RuntimeError(f"SNAP output is empty: {raster_path}")
    if not _is_bigtiff(raster_path):
        raise RuntimeError(f"SNAP output is not a valid BigTIFF: {raster_path}")

    try:
        with rasterio.open(raster_path) as dataset:
            if dataset.width <= 0 or dataset.height <= 0:
                raise RuntimeError("SNAP output has invalid dimensions")
            if dataset.count != len(polarizations):
                raise RuntimeError(
                    f"SNAP output has {dataset.count} band(s); expected {len(polarizations)} for {','.join(polarizations)}"
                )
            if dataset.crs is None or CRS.from_user_input(dataset.crs) != CRS.from_user_input(target_crs):
                raise RuntimeError(f"SNAP output CRS does not match expected {target_crs}")

            transform = dataset.transform
            affine = [float(value) for value in tuple(transform)[:6]]
            determinant = transform.a * transform.e - transform.b * transform.d
            if not all(math.isfinite(value) for value in affine) or not math.isfinite(determinant) or abs(determinant) <= 1e-15:
                raise RuntimeError("SNAP output affine transform is non-finite or non-invertible")
            col_spacing = math.hypot(transform.a, transform.d)
            row_spacing = math.hypot(transform.b, transform.e)
            tolerance = max(1e-6, resolution_m * 0.01)
            if abs(col_spacing - resolution_m) > tolerance or abs(row_spacing - resolution_m) > tolerance:
                raise RuntimeError(
                    f"SNAP output pixel spacing ({col_spacing:g}, {row_spacing:g}) does not match expected {resolution_m:g} m"
                )

            valid_pixels: list[int] = []
            for band in range(1, dataset.count + 1):
                band_valid = 0
                for _, window in dataset.block_windows(band):
                    block = dataset.read(band, window=window, masked=True)
                    raw = np.asarray(block.data)
                    valid = np.isfinite(raw) & ~np.ma.getmaskarray(block)
                    band_valid += int(valid.sum())
                if band_valid == 0:
                    raise RuntimeError(f"SNAP output band {band} contains no readable finite pixels")
                valid_pixels.append(band_valid)

            metadata = {
                "width": dataset.width,
                "height": dataset.height,
                "band_count": dataset.count,
                "crs": CRS.from_user_input(dataset.crs).to_string(),
                "transform": affine,
                "dtypes": list(dataset.dtypes),
                "nodata": list(dataset.nodatavals),
                "valid_pixels_by_band": valid_pixels,
                "fully_read_by_windows": True,
                "bigtiff": True,
            }
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"SNAP output is corrupt or unreadable: {raster_path}: {exc}") from exc

    stat = raster_path.stat()
    metadata["file_size_bytes"] = stat.st_size
    metadata["file_mtime_ns"] = stat.st_mtime_ns
    return metadata


def validate_processing_receipt(
    raster_path: str | Path,
    receipt_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Validate an AstraX SNAP completion receipt, if one exists for this raster."""
    raster = Path(raster_path).expanduser().resolve()
    receipt = Path(receipt_path).expanduser().resolve() if receipt_path else processing_receipt_path(raster)
    if not receipt.is_file():
        if receipt_path is not None:
            raise RuntimeError(f"SNAP processing receipt is missing: {receipt}")
        return None
    try:
        data = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"SNAP processing receipt is unreadable: {receipt}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"SNAP processing receipt must contain a JSON object: {receipt}")
    if data.get("completion_state") != "COMPLETED":
        raise RuntimeError(f"SNAP output is not complete (state={data.get('completion_state', 'UNKNOWN')})")
    if data.get("return_code") != 0:
        raise RuntimeError(f"SNAP output has non-zero or missing return code: {data.get('return_code')}")
    if Path(str(data.get("output_path", ""))).expanduser().resolve() != raster:
        raise RuntimeError("SNAP processing receipt belongs to a different output path")
    if data.get("completion_marker_verified") is not True:
        raise RuntimeError("SNAP processing receipt does not verify the completion log marker")
    log_path = data.get("log_path")
    if not log_path or not snap_log_has_completion_marker(log_path):
        raise RuntimeError("SNAP completion log is missing or incomplete")

    expected = data.get("output_validation")
    if not isinstance(expected, dict) or expected.get("fully_read_by_windows") is not True:
        raise RuntimeError("SNAP receipt has no complete raster read validation")
    if not isinstance(data.get("resource_config"), dict):
        raise RuntimeError("SNAP receipt has no resource configuration record")
    if not isinstance(data.get("duration_seconds"), (int, float)) or data["duration_seconds"] < 0:
        raise RuntimeError("SNAP receipt has no valid processing duration")
    expected_transform = expected.get("transform")
    if not isinstance(expected_transform, list) or len(expected_transform) != 6:
        raise RuntimeError("SNAP receipt has no valid expected affine transform")
    if any(not isinstance(expected.get(key), int) or expected[key] <= 0 for key in ("width", "height", "band_count")):
        raise RuntimeError("SNAP receipt has invalid expected raster dimensions or band count")
    if not expected.get("crs") or not expected.get("dtypes"):
        raise RuntimeError("SNAP receipt has incomplete expected raster CRS or data types")
    if not raster.is_file():
        raise RuntimeError(f"SNAP output is missing: {raster}")
    stat = raster.stat()
    if stat.st_size <= 0 or stat.st_size != expected.get("file_size_bytes"):
        raise RuntimeError("SNAP output is missing, empty, or has changed size since validation")
    if stat.st_mtime_ns != expected.get("file_mtime_ns"):
        raise RuntimeError("SNAP output has changed since completion validation")
    try:
        with rasterio.open(raster) as dataset:
            observed = {
                "width": dataset.width,
                "height": dataset.height,
                "band_count": dataset.count,
                "crs": dataset.crs.to_string() if dataset.crs else None,
                "transform": [float(value) for value in tuple(dataset.transform)[:6]],
                "dtypes": list(dataset.dtypes),
            }
    except Exception as exc:
        raise RuntimeError(f"SNAP output is corrupt or unreadable: {raster}: {exc}") from exc
    for key in ("width", "height", "band_count", "crs", "dtypes"):
        if observed[key] != expected.get(key):
            raise RuntimeError(f"SNAP output {key} does not match its completion receipt")
    if not np.allclose(observed["transform"], expected_transform, rtol=0.0, atol=1e-9):
        raise RuntimeError("SNAP output affine transform does not match its completion receipt")
    if not _is_bigtiff(raster):
        raise RuntimeError("SNAP output is no longer a valid BigTIFF")
    return data


def assert_snap_output_complete(raster_path: str | Path) -> dict[str, Any] | None:
    """Reject known running, failed, interrupted, or altered AstraX SNAP outputs."""
    raster = Path(raster_path).expanduser().resolve()
    receipt = validate_processing_receipt(raster)
    if receipt is not None:
        return receipt
    # Older AstraX runs predate receipts but wrote a sibling *_snap.log. Refuse
    # known truncated logs while retaining compatibility for completed legacy logs.
    legacy_log = raster.with_name(raster.stem + "_snap.log")
    if legacy_log.is_file() and not snap_log_has_completion_marker(legacy_log):
        raise RuntimeError(f"SNAP output has a known incomplete legacy log: {legacy_log}")
    return None


def find_gpt(explicit_path: str | Path | None = None) -> str:
    """Locate SNAP's Graph Processing Tool (gpt.exe/gpt)."""
    if explicit_path:
        candidate = Path(explicit_path).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        raise FileNotFoundError(f"SNAP GPT executable was not found: {candidate}")

    on_path = shutil.which("gpt") or shutil.which("gpt.exe")
    if on_path:
        return on_path

    candidates = [
        Path(r"C:\Program Files\esa-snap\bin\gpt.exe"),
        Path(r"C:\Program Files\ESA SNAP\bin\gpt.exe"),
        Path(r"C:\Program Files\snap\bin\gpt.exe"),
        Path(r"C:\Program Files\Sentinel Application Platform\bin\gpt.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError(
        "SNAP GPT was not found. Install ESA SNAP and pass --gpt with the full path to gpt.exe, "
        "or add the SNAP bin directory to PATH."
    )


def build_grd_preprocessing_graph(
    input_path: str | Path,
    output_path: str | Path,
    polarizations: Sequence[str] = ("VV", "VH"),
    resolution_m: float = 20.0,
    target_crs: str | None = None,
    roi_wkt: str | None = None,
    roi_early_wkt: str | None = None,
) -> ET.ElementTree:
    """Build a SNAP GRD graph: orbit, thermal noise, border noise, Sigma0 calibration, terrain correction, GeoTIFF.

    Sigma0 is kept in linear units (not converted to dB) for downstream detection.
    nodataValueAtSea is false so ocean pixels are retained.
    """
    source = Path(input_path).expanduser().resolve()
    destination = Path(output_path).expanduser().resolve()
    if resolution_m <= 0:
        raise ValueError("resolution_m must be positive")
    if (roi_wkt is None) != (roi_early_wkt is None):
        raise ValueError("both the final ROI and buffered early-subset geometries are required")
    pols = [p.strip().upper() for p in polarizations if p.strip()]
    if not pols or any(p not in {"VV", "VH", "HH", "HV"} for p in pols):
        raise ValueError("polarizations must contain one or more of VV, VH, HH, HV")
    target_crs = _resolve_target_crs(source, target_crs)
    crs = CRS.from_user_input(target_crs)
    authority = crs.to_authority()
    if authority is None:
        raise ValueError(
            "SNAP Terrain-Correction requires an authority-coded CRS "
            "(for example a local UTM EPSG code); the supplied CRS has no recognized authority code."
        )
    map_projection = f"{authority[0]}:{authority[1]}"

    graph = ET.Element("graph", {"id": "AstraX_Sentinel1_GRD_ROI_Preprocessing" if roi_wkt else "Person1_Sentinel1_GRD_Preprocessing"})
    ET.SubElement(graph, "version").text = "1.0"

    def node(node_id: str, operator: str, source_refs: Sequence[str], parameters: dict[str, str]) -> None:
        entry = ET.SubElement(graph, "node", {"id": node_id})
        ET.SubElement(entry, "operator").text = operator
        if source_refs:
            sources = ET.SubElement(entry, "sources")
            for ref in source_refs:
                ET.SubElement(sources, "sourceProduct", {"refid": ref})
        params = ET.SubElement(entry, "parameters")
        for key, value in parameters.items():
            ET.SubElement(params, key).text = value

    node("Read", "Read", [], {"file": str(source)})
    node(
        "Apply-Orbit-File", "Apply-Orbit-File", ["Read"],
        {"orbitType": "Sentinel Precise (Auto Download)", "polyDegree": "3", "continueOnFail": "false"},
    )
    first_processing_node = "Apply-Orbit-File"
    if roi_wkt:
        node(
            "Subset-PreProcessing", "Subset", ["Apply-Orbit-File"],
            {"geoRegion": roi_early_wkt or "", "copyMetadata": "true"},
        )
        first_processing_node = "Subset-PreProcessing"
    node(
        "ThermalNoiseRemoval", "ThermalNoiseRemoval", [first_processing_node],
        {"removeThermalNoise": "true", "reIntroduceThermalNoise": "false", "selectedPolarisations": ""},
    )
    node("Remove-GRD-Border-Noise", "Remove-GRD-Border-Noise", ["ThermalNoiseRemoval"], {})
    node(
        "Calibration", "Calibration", ["Remove-GRD-Border-Noise"],
        {
            "auxFile": "Latest Auxiliary File",
            "externalAuxFile": "",
            "outputImageInComplex": "false",
            "outputImageScaleInDb": "false",
            "outputSigmaBand": "true",
            "outputGammaBand": "false",
            "outputBetaBand": "false",
            "selectedPolarisations": ",".join(pols),
        },
    )
    node(
        "Terrain-Correction", "Terrain-Correction", ["Calibration"],
        {
            "sourceBands": "",
            "demName": "SRTM 3Sec",
            "externalDEMFile": "",
            "externalDEMNoDataValue": "0.0",
            "externalDEMApplyEGM": "true",
            "demResamplingMethod": "BILINEAR_INTERPOLATION",
            "imgResamplingMethod": "BILINEAR_INTERPOLATION",
            "pixelSpacingInMeter": str(float(resolution_m)),
            "mapProjection": map_projection,
            "alignToStandardGrid": "false",
            "standardGridOriginX": "0.0",
            "standardGridOriginY": "0.0",
            "nodataValueAtSea": "false",
            "saveDEM": "false",
            "saveLatLon": "false",
            "saveIncidenceAngleFromEllipsoid": "false",
            "saveLocalIncidenceAngle": "false",
            "saveProjectedLocalIncidenceAngle": "false",
            "saveLayoverShadowMask": "false",
            "saveSelectedSourceBand": "true",
        },
    )
    write_source = "Terrain-Correction"
    if roi_wkt:
        node(
            "Subset-Final-ROI", "Subset", ["Terrain-Correction"],
            {"geoRegion": roi_wkt, "copyMetadata": "true"},
        )
        write_source = "Subset-Final-ROI"
    node("Write", "Write", [write_source], {"file": str(destination), "formatName": "GeoTIFF-BigTIFF"})
    return ET.ElementTree(graph)


def run_snap_preprocessing(
    input_path: str | Path,
    output_path: str | Path,
    gpt_path: str | Path | None = None,
    graph_path: str | Path | None = None,
    polarizations: Sequence[str] = ("VV", "VH"),
    resolution_m: float = 20.0,
    target_crs: str | None = None,
    timeout_seconds: int = 7200,
    resource_config_path: str | Path | None = None,
    parallelism: int | None = None,
    tile_cache: str | None = None,
    clear_cache: bool | None = None,
    roi_wkt: str | None = None,
    roi_early_wkt: str | None = None,
) -> SnapRunResult:
    source = Path(input_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    info = inspect_satellite_input(source)
    if info.kind not in {"sentinel1_safe", "sentinel1_zip"} or not info.valid:
        raise ValueError("SNAP GRD preprocessing requires a valid Sentinel-1 SAFE directory or SAFE ZIP archive")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    target_crs = _resolve_target_crs(source, target_crs)

    resources = load_snap_resource_config(
        resource_config_path, parallelism=parallelism, tile_cache=tile_cache, clear_cache=clear_cache,
    )

    executable = find_gpt(gpt_path)
    if graph_path:
        graph_file = Path(graph_path).expanduser().resolve()
    else:
        graph_file = target.parent / f"{target.stem}_snap_graph.xml"
    log_file = target.parent / f"{target.stem}_snap.log"
    receipt_file = processing_receipt_path(target)
    for candidate in (target, graph_file, log_file, receipt_file):
        if candidate.exists():
            raise FileExistsError(f"Refusing to overwrite existing SNAP product or run artifact: {candidate}")

    target.parent.mkdir(parents=True, exist_ok=True)
    graph_file.parent.mkdir(parents=True, exist_ok=True)
    graph = build_grd_preprocessing_graph(
        source, target, polarizations, resolution_m, target_crs,
        roi_wkt=roi_wkt, roi_early_wkt=roi_early_wkt,
    )
    graph.write(graph_file, encoding="utf-8", xml_declaration=True)

    installed_heap = _installed_heap_limit(executable)
    resource_record = resources.as_dict(installed_heap)
    command = [executable, str(graph_file), "-q", str(resources.parallelism), "-c", resources.tile_cache]
    if resources.clear_cache:
        command.append("-x")
    started_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    started_clock = time.monotonic()
    receipt: dict[str, Any] = {
        "schema_version": "1.0",
        "completion_state": "RUNNING",
        "return_code": None,
        "started_at_utc": started_at,
        "finished_at_utc": None,
        "duration_seconds": None,
        "input_path": str(source),
        "output_path": str(target),
        "graph_path": str(graph_file),
        "log_path": str(log_file),
        "resource_config": resource_record,
        "completion_marker_verified": False,
        "output_validation": None,
    }
    _atomic_write_json(receipt_file, receipt)
    process: subprocess.Popen | None = None

    def finish(state: str, return_code: int | None, error: str | None = None,
               output_validation: dict[str, Any] | None = None) -> None:
        receipt.update({
            "completion_state": state,
            "return_code": return_code,
            "finished_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "duration_seconds": round(time.monotonic() - started_clock, 3),
            "completion_marker_verified": snap_log_has_completion_marker(log_file),
            "output_validation": output_validation,
        })
        if error:
            receipt["error"] = error
        _atomic_write_json(receipt_file, receipt)

    def stop_process(child: subprocess.Popen) -> int | None:
        if child.poll() is not None:
            return child.returncode
        try:
            if os.name == "nt" and hasattr(signal, "CTRL_BREAK_EVENT"):
                child.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                child.terminate()
        except (OSError, ProcessLookupError):
            pass
        try:
            return child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            return child.wait()

    command_env = os.environ.copy()
    existing_java_options = command_env.get("_JAVA_OPTIONS", "").strip()
    command_env["_JAVA_OPTIONS"] = (existing_java_options + " " if existing_java_options else "") + f"-Xmx{resources.java_heap_limit}"

    try:
        with log_file.open("xb") as log_stream:
            header = (
                "ASTRAX SNAP RUN\n"
                f"COMMAND: {subprocess.list2cmdline(command)}\n"
                f"RESOURCE_CONFIG: {json.dumps(resource_record, sort_keys=True)}\n"
                "OUTPUT_BEGIN\n"
            )
            log_stream.write(header.encode("utf-8"))
            log_stream.flush()
            popen_kwargs: dict[str, Any] = {
                "stdout": log_stream,
                "stderr": subprocess.STDOUT,
                "env": command_env,
            }
            if os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
                popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            elif os.name != "nt":
                popen_kwargs["start_new_session"] = True
            process = subprocess.Popen(command, **popen_kwargs)
            try:
                return_code = process.wait(timeout=timeout_seconds)
            except KeyboardInterrupt as exc:
                return_code = stop_process(process)
                finish("INTERRUPTED", return_code, "SNAP processing was interrupted")
                raise SnapInterruptedError(f"SNAP processing was interrupted. See receipt: {receipt_file}") from exc
            except subprocess.TimeoutExpired as exc:
                return_code = stop_process(process)
                finish("TIMED_OUT", return_code, f"SNAP exceeded {timeout_seconds} seconds")
                raise TimeoutError(f"SNAP exceeded {timeout_seconds} seconds. See log: {log_file}") from exc

        if return_code != 0:
            raise RuntimeError(f"SNAP failed with exit code {return_code}. See log: {log_file}")
        if not snap_log_has_completion_marker(log_file):
            raise RuntimeError(f"SNAP log has no completion marker; output is incomplete: {log_file}")
        raster_validation = _inspect_completed_raster(
            target, polarizations=polarizations, target_crs=target_crs, resolution_m=resolution_m,
        )
        finish("COMPLETED", return_code, output_validation=raster_validation)
    except KeyboardInterrupt as exc:
        return_code = stop_process(process) if process is not None else None
        finish("INTERRUPTED", return_code, "SNAP processing was interrupted")
        raise SnapInterruptedError(f"SNAP processing was interrupted. See receipt: {receipt_file}") from exc
    except SnapInterruptedError:
        raise
    except TimeoutError:
        raise
    except Exception as exc:
        if receipt.get("completion_state") == "RUNNING":
            return_code = process.poll() if process is not None else None
            finish("FAILED", return_code, str(exc))
        raise

    return SnapRunResult(
        input_path=str(source), output_path=str(target), graph_path=str(graph_file),
        command=tuple(command), return_code=return_code, log_path=str(log_file),
        completion_state="COMPLETED", duration_seconds=receipt["duration_seconds"],
        receipt_path=str(receipt_file), resource_config=resource_record,
    )
