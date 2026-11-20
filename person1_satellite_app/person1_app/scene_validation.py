from __future__ import annotations

import hashlib
import json
import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj import CRS
from rasterio.warp import transform_bounds

from .snap import processing_receipt_path, snap_log_has_completion_marker, validate_processing_receipt

_REQUIRED_SNAP_OPERATORS = {
    "Apply-Orbit-File",
    "ThermalNoiseRemoval",
    "Remove-GRD-Border-Noise",
    "Calibration",
    "Terrain-Correction",
    "Write",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_aware_datetime(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    candidate = value.strip()
    try:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _load_metadata(path: str | Path | None) -> tuple[dict[str, Any], list[dict[str, str]]]:
    checks: list[dict[str, str]] = []
    if path is None:
        return {}, checks
    metadata_path = Path(path).expanduser().resolve()
    if not metadata_path.is_file():
        raise FileNotFoundError(f"Scene metadata JSON does not exist: {metadata_path}")
    try:
        content = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Unable to parse scene metadata JSON: {metadata_path}: {exc}") from exc
    if not isinstance(content, dict):
        raise ValueError("Scene metadata JSON root must be an object")
    checks.append({"name": "scene_metadata_json", "status": "PASS", "detail": f"Loaded {metadata_path}"})
    return content, checks


def _bbox_from_metadata(metadata: dict[str, Any]) -> tuple[float, float, float, float] | None:
    bbox = metadata.get("footprint_bbox")
    if bbox is None:
        return None
    if not isinstance(bbox, dict):
        raise ValueError("footprint_bbox must be an object")
    keys = ("min_longitude", "min_latitude", "max_longitude", "max_latitude")
    try:
        values = tuple(float(bbox[key]) for key in keys)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("footprint_bbox requires numeric min_longitude, min_latitude, max_longitude and max_latitude") from exc
    west, south, east, north = values
    if not all(math.isfinite(v) for v in values):
        raise ValueError("footprint_bbox values must be finite")
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south <= 90 and -90 <= north <= 90):
        raise ValueError("footprint_bbox coordinates are outside longitude/latitude limits")
    if west >= east or south >= north:
        raise ValueError("footprint_bbox must have min values smaller than max values")
    return values


def _inspect_snap_graph(path: str | Path, raster_path: Path) -> dict[str, Any]:
    graph_path = Path(path).expanduser().resolve()
    if not graph_path.is_file():
        return {
            "path": str(graph_path), "exists": False, "operators": [],
            "missing_required_operators": sorted(_REQUIRED_SNAP_OPERATORS),
            "write_target_matches_raster": False,
            "sha256": None,
        }
    try:
        root = ET.parse(graph_path).getroot()
    except (ET.ParseError, OSError) as exc:
        return {
            "path": str(graph_path), "exists": True, "parse_error": str(exc),
            "operators": [], "missing_required_operators": sorted(_REQUIRED_SNAP_OPERATORS),
            "write_target_matches_raster": False, "sha256": _sha256(graph_path),
        }
    operators: list[str] = []
    write_targets: list[str] = []
    for node in root.findall(".//node"):
        operator = node.findtext("operator")
        if operator:
            operators.append(operator)
        if operator == "Write":
            target = node.findtext("parameters/file")
            if target:
                write_targets.append(target)
    normalized_raster = str(raster_path.resolve()).casefold()
    matches = any(str(Path(t).expanduser().resolve()).casefold() == normalized_raster for t in write_targets)
    return {
        "path": str(graph_path), "exists": True, "operators": operators,
        "missing_required_operators": sorted(_REQUIRED_SNAP_OPERATORS - set(operators)),
        "write_targets": write_targets,
        "write_target_matches_raster": matches,
        "sha256": _sha256(graph_path),
        "note": "A graph file shows the intended workflow; it does not by itself prove that SNAP successfully executed it for this raster.",
    }


def validate_scene(
    input_path: str | Path,
    metadata_path: str | Path | None = None,
    *,
    band: int = 1,
    sample_size: int = 2048,
    value_scale: str = "auto",
    snap_graph_path: str | Path | None = None,
    snap_log_path: str | Path | None = None,
    snap_receipt_path: str | Path | None = None,
    max_nodata_percent: float = 95.0,
) -> dict[str, Any]:
    """Audit a processed SAR GeoTIFF and optional scene/SNAP metadata.

    This is a metadata and raster-integrity gate. It does not prove vessel presence,
    calibration correctness, or that a vessel detector is accurate.
    """
    source = Path(input_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Scene raster does not exist: {source}")
    if band < 1:
        raise ValueError("band must be >= 1")
    if sample_size < 32:
        raise ValueError("sample_size must be >= 32")
    if value_scale not in {"auto", "linear", "db"}:
        raise ValueError("value_scale must be one of: auto, linear, db")
    if not (0 <= max_nodata_percent < 100):
        raise ValueError("max_nodata_percent must be >= 0 and < 100")

    metadata, checks = _load_metadata(metadata_path)
    errors: list[str] = []
    warnings: list[str] = []
    metadata_summary: dict[str, Any] = {}
    snap_processing: dict[str, Any] | None = None

    default_receipt = processing_receipt_path(source)
    receipt_exists = Path(snap_receipt_path).expanduser().is_file() if snap_receipt_path else default_receipt.is_file()
    if snap_receipt_path or receipt_exists:
        try:
            snap_processing = validate_processing_receipt(source, snap_receipt_path)
            if snap_processing is None:
                errors.append("SNAP processing completion receipt is missing")
            else:
                checks.append({
                    "name": "snap_processing_completion", "status": "PASS",
                    "detail": f"SNAP completed with return code 0 in {snap_processing.get('duration_seconds')} seconds",
                })
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(f"SNAP processing completion validation failed: {exc}")
    elif snap_log_path:
        log_candidate = Path(snap_log_path).expanduser().resolve()
        if not log_candidate.is_file():
            errors.append("SNAP execution log is missing; processing completion cannot be established")
        elif not snap_log_has_completion_marker(log_candidate):
            errors.append("SNAP execution log is incomplete; its completion marker is missing")
        else:
            warnings.append("SNAP log has a completion marker, but no receipt records its subprocess return code")
    elif snap_graph_path:
        warnings.append("SNAP graph was supplied without a completion receipt or execution log")
    else:
        warnings.append("No SNAP completion receipt supplied; this raster's SNAP execution state is unknown")

    provenance = str(metadata.get("data_provenance", "UNKNOWN")).upper()
    if provenance not in {"REAL", "SYNTHETIC", "UNKNOWN"}:
        warnings.append(f"Unrecognized data_provenance {provenance!r}; reported as UNKNOWN")
        provenance = "UNKNOWN"
    metadata_summary["data_provenance"] = provenance
    metadata_summary["provenance_source"] = "operator_supplied_metadata" if metadata else "not_supplied"

    if metadata:
        scene_id = metadata.get("scene_id")
        acquisition = metadata.get("acquisition_time_utc")
        if scene_id:
            checks.append({"name": "scene_id", "status": "PASS", "detail": str(scene_id)})
        else:
            warnings.append("Scene metadata has no scene_id; retain the original Sentinel product identifier")
            checks.append({"name": "scene_id", "status": "WARN", "detail": "Missing scene_id"})
        if acquisition:
            if _parse_aware_datetime(acquisition):
                checks.append({"name": "acquisition_time_utc", "status": "PASS", "detail": str(acquisition)})
            else:
                warnings.append("acquisition_time_utc is not a valid ISO-8601 timestamp with an explicit timezone")
                checks.append({"name": "acquisition_time_utc", "status": "WARN", "detail": str(acquisition)})
        else:
            warnings.append("Acquisition time is missing; do not infer it from file modification time")
            checks.append({"name": "acquisition_time_utc", "status": "WARN", "detail": "Missing"})
    else:
        warnings.append("No scene metadata JSON supplied; provenance, acquisition time and product identity remain unverified")

    try:
        with rasterio.open(source) as dataset:
            if dataset.width <= 0 or dataset.height <= 0 or dataset.count <= 0:
                errors.append("Raster has invalid dimensions or no bands")
            if band > dataset.count:
                raise ValueError(f"Requested band {band}, but raster has only {dataset.count} band(s)")

            crs = dataset.crs
            transform = dataset.transform
            bounds = dataset.bounds
            transform_values = [float(v) for v in tuple(transform)[:6]]
            transform_valid = all(math.isfinite(v) for v in transform_values)
            determinant = transform.a * transform.e - transform.b * transform.d
            transform_valid = transform_valid and abs(determinant) > 1e-15
            if not transform_valid:
                errors.append("Raster geotransform is non-finite or non-invertible")
            else:
                checks.append({"name": "geotransform", "status": "PASS", "detail": "Finite and invertible affine transform"})

            bounds_values = [bounds.left, bounds.bottom, bounds.right, bounds.top]
            bounds_valid = all(math.isfinite(float(v)) for v in bounds_values)
            bounds_valid = bounds_valid and bounds.left < bounds.right and bounds.bottom < bounds.top
            if not bounds_valid:
                errors.append("Raster bounds are invalid or non-finite")
            else:
                checks.append({"name": "bounds", "status": "PASS", "detail": "Finite bounds with positive width and height"})

            if crs is None:
                errors.append("Raster has no CRS; geolocation cannot be validated")
                crs_info = None
            else:
                parsed_crs = CRS.from_user_input(crs)
                crs_info = {
                    "name": parsed_crs.name,
                    "authority": parsed_crs.to_authority(),
                    "is_projected": parsed_crs.is_projected,
                    "is_geographic": parsed_crs.is_geographic,
                    "axis_units": [axis.unit_name for axis in parsed_crs.axis_info],
                }
                checks.append({"name": "crs", "status": "PASS", "detail": parsed_crs.to_string()})
                if parsed_crs.is_geographic:
                    warnings.append("Raster CRS is geographic; pixel resolution is expressed in angular units, not metres")
                elif not parsed_crs.is_projected:
                    warnings.append("Raster CRS is not projected; verify that its units are suitable for metric measurements")
                else:
                    unit_names = {axis.unit_name.lower() for axis in parsed_crs.axis_info}
                    if not any("metre" in unit or "meter" in unit for unit in unit_names):
                        warnings.append(f"Projected CRS axis units are {sorted(unit_names)}; confirm expected metric resolution")

            if metadata.get("crs") and crs is not None:
                try:
                    metadata_crs = CRS.from_user_input(metadata["crs"])
                    raster_crs = CRS.from_user_input(crs)
                    if metadata_crs != raster_crs:
                        warnings.append(f"Metadata CRS ({metadata_crs.to_string()}) differs from raster CRS ({raster_crs.to_string()}); confirm whether metadata describes source or output CRS")
                    else:
                        checks.append({"name": "metadata_crs", "status": "PASS", "detail": "Metadata CRS matches raster CRS"})
                except Exception as exc:  # pyproj exposes several input-specific exception types
                    warnings.append(f"Metadata CRS could not be parsed: {exc}")

            width_m_units = None
            height_m_units = None
            if crs is not None and CRS.from_user_input(crs).is_projected:
                axis = CRS.from_user_input(crs).axis_info
                factor_x = axis[0].unit_conversion_factor if axis else 1.0
                factor_y = axis[1].unit_conversion_factor if len(axis) > 1 else factor_x
                width_m_units = abs(transform.a) * factor_x
                height_m_units = abs(transform.e) * factor_y

            out_height = min(dataset.height, sample_size)
            out_width = min(dataset.width, sample_size)
            sample = dataset.read(
                band,
                out_shape=(out_height, out_width),
                masked=True,
                resampling=rasterio.enums.Resampling.nearest,
            )
            values = np.asarray(sample.astype(np.float64).filled(np.nan), dtype=np.float64)
            finite_mask = np.isfinite(values)
            valid_values = values[finite_mask]
            total_sampled = int(values.size)
            valid_count = int(valid_values.size)
            nodata_percent = 100.0 * (1.0 - valid_count / total_sampled) if total_sampled else 100.0
            if valid_count == 0:
                errors.append(f"Selected band {band} has no valid finite pixels in the sample")
                statistics: dict[str, Any] = {"valid_sample_count": 0}
                negative_percent = None
                zero_percent = None
            else:
                statistics = {
                    "valid_sample_count": valid_count,
                    "min": float(np.min(valid_values)),
                    "max": float(np.max(valid_values)),
                    "mean": float(np.mean(valid_values)),
                    "p02": float(np.percentile(valid_values, 2)),
                    "p50": float(np.percentile(valid_values, 50)),
                    "p98": float(np.percentile(valid_values, 98)),
                }
                negative_percent = 100.0 * float(np.count_nonzero(valid_values < 0)) / valid_count
                zero_percent = 100.0 * float(np.count_nonzero(valid_values == 0)) / valid_count
                if nodata_percent > max_nodata_percent:
                    warnings.append(f"Sampled NoData/invalid fraction is {nodata_percent:.2f}%, above configured limit {max_nodata_percent:.2f}%")
                else:
                    checks.append({"name": "valid_pixel_fraction", "status": "PASS", "detail": f"{100.0 - nodata_percent:.2f}% valid in deterministic sample"})
                if zero_percent > 50:
                    warnings.append(f"{zero_percent:.2f}% of valid sampled pixels are exactly zero; inspect masks, sea handling and product export")

            if value_scale == "linear" and negative_percent is not None and negative_percent > 0:
                warnings.append("Negative values were found despite --value-scale linear; verify the band is calibrated Sigma0 linear and not dB or another data layer")
            elif value_scale == "db" and negative_percent == 0:
                warnings.append("No negative values were found for a band declared as dB; verify scale metadata and selected band")

            if value_scale == "auto":
                scale_observation = (
                    "contains_negative_values_db_or_signed_data_possible" if negative_percent and negative_percent > 0
                    else "nonnegative_values_compatible_with_linear_but_not_proof"
                )
            else:
                scale_observation = f"operator_declared_{value_scale}"

            raster_summary = {
                "path": str(source),
                "size_bytes": source.stat().st_size,
                "sha256": _sha256(source),
                "driver": dataset.driver,
                "width": dataset.width,
                "height": dataset.height,
                "band_count": dataset.count,
                "selected_band": band,
                "selected_band_description": dataset.descriptions[band - 1],
                "selected_band_dtype": dataset.dtypes[band - 1],
                "selected_band_nodata": dataset.nodatavals[band - 1],
                "crs": crs.to_string() if crs else None,
                "crs_info": crs_info,
                "transform": transform_values,
                "bounds": {"left": bounds.left, "bottom": bounds.bottom, "right": bounds.right, "top": bounds.top},
                "pixel_size_native_units": {"x": abs(transform.a), "y": abs(transform.e)},
                "pixel_size_metres_approx": {"x": width_m_units, "y": height_m_units},
                "sample_dimensions": {"width": out_width, "height": out_height},
                "sampled_pixel_count": total_sampled,
                "valid_sample_count": valid_count,
                "nodata_or_invalid_percent_sampled": nodata_percent,
                "negative_percent_valid_sampled": negative_percent,
                "zero_percent_valid_sampled": zero_percent,
                "statistics_sampled": statistics,
                "scale_check": {
                    "requested": value_scale,
                    "observation": scale_observation,
                    "interpretation": "Value distribution is only a diagnostic. It cannot establish the calibration coefficient or processing history.",
                },
                "dataset_tags": dataset.tags(),
                "band_tags": dataset.tags(band),
            }

            if crs is not None and bounds_valid:
                try:
                    geo_bounds = transform_bounds(crs, "EPSG:4326", bounds.left, bounds.bottom, bounds.right, bounds.top, densify_pts=21)
                    raster_summary["bounds_epsg4326"] = {
                        "min_longitude": float(geo_bounds[0]), "min_latitude": float(geo_bounds[1]),
                        "max_longitude": float(geo_bounds[2]), "max_latitude": float(geo_bounds[3]),
                    }
                    try:
                        metadata_bbox = _bbox_from_metadata(metadata)
                    except ValueError as exc:
                        warnings.append(str(exc))
                        metadata_bbox = None
                    if metadata_bbox is not None:
                        west, south, east, north = metadata_bbox
                        overlaps = not (east < geo_bounds[0] or west > geo_bounds[2] or north < geo_bounds[1] or south > geo_bounds[3])
                        if overlaps:
                            checks.append({"name": "metadata_footprint_overlap", "status": "PASS", "detail": "Metadata footprint overlaps raster bounds"})
                        else:
                            warnings.append("Metadata footprint_bbox does not overlap the raster bounds transformed to EPSG:4326")
                except Exception as exc:
                    warnings.append(f"Could not transform raster bounds to EPSG:4326: {exc}")

            if metadata.get("footprint_bbox") and "bounds_epsg4326" not in raster_summary:
                warnings.append("Metadata footprint was supplied but raster geographic bounds could not be calculated")

    except rasterio.errors.RasterioError as exc:
        errors.append(f"Rasterio could not read the raster: {exc}")
        raster_summary = {"path": str(source), "sha256": _sha256(source)}

    snap_graph = _inspect_snap_graph(snap_graph_path, source) if snap_graph_path else None
    if snap_graph_path:
        if not snap_graph.get("exists"):
            warnings.append("SNAP graph path was supplied but the graph file is missing")
        elif snap_graph.get("parse_error"):
            warnings.append("SNAP graph XML could not be parsed")
        elif snap_graph.get("missing_required_operators"):
            warnings.append("SNAP graph is missing expected GRD preprocessing operators: " + ", ".join(snap_graph["missing_required_operators"]))
        elif not snap_graph.get("write_target_matches_raster"):
            warnings.append("SNAP graph Write target does not match the inspected raster path")
        else:
            checks.append({"name": "snap_graph", "status": "PASS", "detail": "Expected GRD operators present and Write target matches raster path"})
    else:
        warnings.append("No SNAP graph supplied; preprocessing history is not independently evidenced by this audit")

    snap_log = None
    if snap_log_path:
        log_path = Path(snap_log_path).expanduser().resolve()
        if log_path.is_file():
            snap_log = {"path": str(log_path), "exists": True, "size_bytes": log_path.stat().st_size, "sha256": _sha256(log_path)}
            checks.append({"name": "snap_log_file", "status": "PASS", "detail": "SNAP log file exists; contents still require operator review"})
        else:
            snap_log = {"path": str(log_path), "exists": False}
            warnings.append("SNAP log path was supplied but the log file does not exist")
    else:
        warnings.append("No SNAP execution log supplied; successful external preprocessing execution is not evidenced")

    if provenance == "REAL":
        warnings.append("REAL provenance is operator-declared metadata; verify the original SAFE/product identifier and retain the source product")
    elif provenance == "SYNTHETIC":
        warnings.append("This scene is declared SYNTHETIC and must remain visibly labelled as synthetic in every output")

    if errors:
        status = "FAILED"
    elif warnings:
        status = "PASS_WITH_WARNINGS"
    else:
        status = "PASS"

    return {
        "schema_version": "1.0",
        "report_type": "sentinel1_scene_validation",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "status": status,
        "readiness": "RASTER_METADATA_VALIDATED_NOT_VESSEL_VALIDATED",
        "source_provenance": provenance,
        "metadata": metadata_summary,
        "raster": raster_summary,
        "snap_graph": snap_graph,
        "snap_log": snap_log,
        "snap_processing": snap_processing,
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
        "limitations": [
            "A completed AstraX SNAP receipt proves a zero exit code, completion marker and full block-wise raster read; it does not authenticate the source SAFE.",
            "Without a receipt, graph/log evidence cannot establish the SNAP subprocess return code.",
            "It does not distinguish ocean from land or quantify coastline clutter without a validated mask/reference layer.",
            "It does not confirm any vessel candidate, identity, AIS status or model accuracy.",
            "Use original SAFE metadata, SNAP logs, a visual review and independent geographic checks before making real-scene claims.",
        ],
    }


def save_scene_validation_report(report: dict[str, Any], output_path: str | Path) -> Path:
    destination = Path(output_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return destination
