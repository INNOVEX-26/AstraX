"""Preserve SNAP's completed native TIFF and finalize a BigTIFF derivative."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import rasterio
from rasterio.shutil import copy as raster_copy

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "person1_satellite_app"
sys.path.insert(0, str(APP))

from person1_app.raster import create_preview, inspect_raster, save_raster_report  # noqa: E402
from person1_app.snap import (  # noqa: E402
    _inspect_completed_raster,
    _is_bigtiff,
    _atomic_write_json,
    processing_receipt_path,
    snap_log_has_completion_marker,
    validate_processing_receipt,
)

OUT = APP / "outputs/roi_products/candidate_B"
SOURCE = OUT / "S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573_Candidate_B_ROI_50km_10m_VV_VH.tif"
FINAL = OUT / "Candidate_B_verified_BigTIFF_VV_VH.tif"
SOURCE_RECEIPT = processing_receipt_path(SOURCE)
FINAL_RECEIPT = processing_receipt_path(FINAL)
EXPECTED_CRS = "EPSG:32644"
EXPECTED_POLARIZATIONS = ("VV", "VH")
EXPECTED_RESOLUTION = 10.0


def main() -> int:
    if not SOURCE.is_file() or not SOURCE_RECEIPT.is_file():
        raise FileNotFoundError("Completed SNAP raster and its validation receipt are required")
    if FINAL.exists() or FINAL_RECEIPT.exists():
        raise FileExistsError("Refusing to overwrite an existing verified BigTIFF or its receipt")
    source_receipt = json.loads(SOURCE_RECEIPT.read_text(encoding="utf-8"))
    if source_receipt.get("return_code") != 0 or source_receipt.get("completion_marker_verified") is not True:
        raise RuntimeError("SNAP must have exited zero and logged its completion marker before conversion")
    log_path = Path(source_receipt["log_path"])
    if not snap_log_has_completion_marker(log_path):
        raise RuntimeError("The captured SNAP log does not contain the completion marker")
    with rasterio.open(SOURCE) as native:
        if native.count != 2 or native.crs is None or native.crs.to_string() != EXPECTED_CRS:
            raise RuntimeError("The native SNAP output does not have the expected VV/VH bands and CRS")
        if abs(native.transform.a - EXPECTED_RESOLUTION) > 0.1 or abs(native.transform.e + EXPECTED_RESOLUTION) > 0.1:
            raise RuntimeError("The native SNAP output does not have 10 m pixel spacing")
        source_layout = {"width": native.width, "height": native.height, "count": native.count,
                         "crs": native.crs.to_string(), "transform": list(native.transform)[:6],
                         "dtypes": list(native.dtypes), "nodatavals": list(native.nodatavals)}
    if _is_bigtiff(SOURCE):
        raise RuntimeError("The source already is BigTIFF; a format conversion is not appropriate")

    raster_copy(SOURCE, FINAL, driver="GTiff", BIGTIFF="YES")
    with rasterio.open(FINAL, "r+") as output:
        if output.count != 2:
            raise RuntimeError(f"Converted output has {output.count} bands instead of two")
        for index, polarization in enumerate(EXPECTED_POLARIZATIONS, 1):
            output.set_band_description(index, f"Sigma0_{polarization}")
            output.update_tags(index, POLARIZATION=polarization, VALUE_SCALE="linear Sigma0")
        output.update_tags(
            ASTRAx_PROCESSING="SNAP Sentinel-1 GRD ROI; lossless BigTIFF container conversion",
            ASTRAx_NATIVE_SNAP_OUTPUT=SOURCE.name,
            ASTRAx_POLARIZATION_ORDER="VV,VH as selected in the SNAP Calibration graph",
        )

    try:
        if not _is_bigtiff(FINAL):
            raise RuntimeError("GDAL did not create a BigTIFF despite BIGTIFF=YES")
        validation = _inspect_completed_raster(
            FINAL, polarizations=EXPECTED_POLARIZATIONS, target_crs=EXPECTED_CRS,
            resolution_m=EXPECTED_RESOLUTION,
        )
        with rasterio.open(FINAL) as output:
            if output.width < 4900 or output.width > 5100 or output.height < 4900 or output.height > 5100:
                raise RuntimeError(f"Unexpected ROI raster dimensions: {output.width} x {output.height}")
            if output.descriptions != ("Sigma0_VV", "Sigma0_VH"):
                raise RuntimeError(f"Band mapping was not retained: {output.descriptions}")
            bounds = [float(value) for value in output.bounds]
            transform = [float(value) for value in output.transform][:6]
            nodata = list(output.nodatavals)
            block_windows_read = True
            band_statistics = []
            for band in range(1, output.count + 1):
                sample = output.read(band, out_shape=(512, 512), resampling=rasterio.enums.Resampling.average,
                                     masked=True)
                values = sample.compressed()
                band_statistics.append({
                    "band": band, "name": output.descriptions[band - 1],
                    "finite_sample_count": int(values.size), "sample_min": float(values.min()),
                    "sample_max": float(values.max()), "sample_mean": float(values.mean()),
                    "sample_median": float(__import__("numpy").median(values)),
                })
    except Exception:
        # Keep any failed conversion artifact and the native SNAP output for diagnosis.
        raise

    report = inspect_raster(FINAL)
    report.update({"native_snap_output": str(SOURCE.resolve()),
                   "container_conversion": "GDAL GTiff BIGTIFF=YES; raster values and georeferencing preserved",
                   "native_snap_output_header_was_bigtiff": False,
                   "band_names": ["Sigma0_VV", "Sigma0_VH"]})
    save_raster_report(report, OUT / "raster_inspection.json")
    vv_preview = create_preview(FINAL, OUT / "preview_VV.png", band=1)
    vh_preview = create_preview(FINAL, OUT / "preview_VH.png", band=2)

    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    completed_receipt = {
        **source_receipt,
        "schema_version": "1.0",
        "completion_state": "COMPLETED",
        "return_code": 0,
        "finished_at_utc": now,
        "output_path": str(FINAL.resolve()),
        "output_validation": validation,
        "completion_marker_verified": True,
        "post_processing": {
            "operation": "Lossless GeoTIFF container copy to forced BigTIFF",
            "creation_options": {"driver": "GTiff", "BIGTIFF": "YES"},
            "native_snap_output": str(SOURCE.resolve()),
            "native_snap_output_header_was_bigtiff": False,
            "native_snap_output_preserved": True,
            "source_layout": source_layout,
        },
    }
    completed_receipt.pop("error", None)
    _atomic_write_json(FINAL_RECEIPT, completed_receipt)
    validated_receipt = validate_processing_receipt(FINAL)
    if not validated_receipt or validated_receipt.get("completion_state") != "COMPLETED":
        raise RuntimeError("The finalized BigTIFF receipt did not pass AstraX receipt validation")

    final_status = {
        "completion_state": "COMPLETED", "snap_return_code": 0,
        "snap_duration_seconds": source_receipt["duration_seconds"],
        "native_snap_output": str(SOURCE.resolve()), "native_snap_output_receipt_state": source_receipt["completion_state"],
        "output_path": str(FINAL.resolve()), "receipt_path": str(FINAL_RECEIPT.resolve()),
        "log_path": str(log_path.resolve()), "graph_path": source_receipt["graph_path"],
        "resource_config": source_receipt["resource_config"],
        "dimensions": [source_layout["width"], source_layout["height"]],
        "crs": EXPECTED_CRS, "resolution_m": [EXPECTED_RESOLUTION, EXPECTED_RESOLUTION],
        "bounds": bounds, "nodata": nodata,
        "valid_pixels_by_band": validation["valid_pixels_by_band"],
        "band_statistics_sampled": band_statistics, "all_windows_read": block_windows_read,
        "bigtiff": validation["bigtiff"], "previews": [vv_preview, vh_preview],
    }
    (OUT / "process_status.json").write_text(json.dumps(final_status, indent=2) + "\n", encoding="utf-8")
    (OUT / "raster_validation_report.json").write_text(json.dumps(final_status, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(final_status, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
