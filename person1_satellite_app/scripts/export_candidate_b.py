"""Export real Candidate B CFAR runs as georeferenced GeoJSON and summaries."""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "person1_satellite_app"
sys.path.insert(0, str(APP))

import rasterio

OUT = APP / "outputs/roi_products/candidate_B"
RASTER = OUT / "Candidate_B_verified_BigTIFF_VV_VH.tif"
REPORTS = {"VV": OUT / "detections_VV.json", "VH": OUT / "detections_VH.json"}
PARAMETERS = {
    "detector": "CA-CFAR 2D",
    "tile_size_pixels": 1024,
    "overlap_pixels": 128,
    "guard_radius_pixels": 2,
    "training_radius_pixels": 8,
    "probability_false_alarm": 1e-5,
    "minimum_component_pixels": 1,
    "maximum_component_pixels": 5000,
    "minimum_peak_to_background": 3.0,
    "minimum_valid_training_fraction": 0.5,
    "input_scale_cli": "auto",
    "input_scale_observed": "linear",
    "overlap_nms_iou_threshold": 0.45,
    "band_mapping": {"1": "VV", "2": "VH"},
}


def quantiles(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"min": None, "median": None, "p90": None, "p99": None, "max": None}
    values.sort()
    def at(fraction: float) -> float:
        index = (len(values) - 1) * fraction
        low, high = math.floor(index), math.ceil(index)
        if low == high:
            return float(values[low])
        return float(values[low] * (high - index) + values[high] * (index - low))
    return {"min": float(values[0]), "median": at(0.5), "p90": at(0.9),
            "p99": at(0.99), "max": float(values[-1])}


def main() -> int:
    if not RASTER.is_file() or any(not path.is_file() for path in REPORTS.values()):
        raise FileNotFoundError("The verified raster and both actual CFAR reports are required")
    with rasterio.open(RASTER) as raster:
        if raster.crs is None or raster.crs.to_epsg() != 32644 or raster.count != 2:
            raise RuntimeError("Candidate B raster CRS or band count changed after verification")
        raster_bounds = [float(value) for value in raster.bounds]
        raster_transform = [float(value) for value in raster.transform][:6]

    features = []
    combined_records = []
    per_pol = {}
    for polarization, report_path in REPORTS.items():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        band = 1 if polarization == "VV" else 2
        if report.get("status") != "completed" or report.get("band") != band:
            raise RuntimeError(f"Unexpected CFAR result for {polarization}: {report_path}")
        records = report.get("detections", [])
        ratios, confidences, sizes = [], [], []
        for index, raw in enumerate(records, 1):
            details = raw.get("detector_details", {})
            ratio = float(details.get("peak_to_background", 0.0))
            confidence = float(raw.get("confidence", 0.0))
            count = int(details.get("pixel_count", raw.get("pixel_count", 0)))
            ratios.append(ratio)
            confidences.append(confidence)
            sizes.append(float(count))
            record = {**raw, "detection_id": f"{polarization}-{index:06d}",
                      "polarization": polarization, "band": band,
                      "score_name": "peak_to_background", "score": ratio}
            combined_records.append(record)
            geometry = raw.get("footprint_geojson")
            if not geometry:
                raise RuntimeError(f"Detection {record['detection_id']} lacks WGS84 georeferencing")
            features.append({"type": "Feature", "id": record["detection_id"], "geometry": geometry,
                             "properties": {
                                 "detection_id": record["detection_id"], "polarization": polarization,
                                 "band": band, "detector": raw.get("detector", "CFAR-CA-2D"),
                                 "confidence": confidence, "score_name": "peak_to_background",
                                 "score": ratio, "pixel_count": count,
                                 "longitude": raw.get("longitude"), "latitude": raw.get("latitude"),
                                 "bbox_px": raw.get("bbox_px"),
                                 "peak_intensity_linear_sigma0": details.get("peak_intensity"),
                                 "background_mean_linear_sigma0": details.get("background_mean"),
                             }})
        per_pol[polarization] = {
            "band": band, "detection_count": len(records),
            "confidence": quantiles(confidences),
            "peak_to_background": quantiles(ratios),
            "component_pixels": quantiles(sizes),
            "top_10_by_peak_to_background": [
                {"detection_id": item["detection_id"], "longitude": item.get("longitude"),
                 "latitude": item.get("latitude"), "confidence": item.get("confidence"),
                 "peak_to_background": item.get("detector_details", {}).get("peak_to_background"),
                 "pixel_count": item.get("detector_details", {}).get("pixel_count"),
                 "bbox_px": item.get("bbox_px")}
                for item in sorted(records, key=lambda item: item.get("detector_details", {}).get("peak_to_background", 0),
                                   reverse=True)[:10]
            ],
        }

    stats = {
        "status": "completed", "source_raster": str(RASTER.resolve()),
        "source_crs": "EPSG:32644", "source_bounds_projected_m": raster_bounds,
        "source_transform": raster_transform, "polarizations": per_pol,
        "total_detection_records": len(features), "parameters": PARAMETERS,
        "interpretation": "CFAR detections are SAR candidates, not confirmed ships. High counts can include speckle, coast/land returns, bright structures, wakes, and other clutter; human review and independent verification are required.",
        "geojson": str((OUT / "candidate_B_detections.geojson").resolve()),
        "combined_report": str((OUT / "candidate_B_cfar_combined.json").resolve()),
    }
    collection = {"type": "FeatureCollection", "name": "Candidate B CFAR SAR detection candidates",
                  "properties": {"source_raster": str(RASTER.resolve()), "crs": "EPSG:4326",
                                 "parameters": PARAMETERS}, "features": features}
    (OUT / "candidate_B_detections.geojson").write_text(json.dumps(collection, indent=2) + "\n", encoding="utf-8")
    combined = {"status": "completed", "input": str(RASTER.resolve()), "detector": "cfar",
                "tile_size": 1024, "overlap": 128, "parameters": PARAMETERS,
                "detection_count": len(combined_records), "detections": combined_records,
                "per_polarization": per_pol}
    (OUT / "candidate_B_cfar_combined.json").write_text(json.dumps(combined, indent=2) + "\n", encoding="utf-8")
    (OUT / "detection_statistics.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")

    preview_records = sorted(combined_records,
                             key=lambda item: item.get("detector_details", {}).get("peak_to_background", 0),
                             reverse=True)[:200]
    preview = {**combined, "detections": preview_records, "detection_count": len(preview_records),
               "preview_selection": "200 highest peak_to_background scores across VV and VH"}
    (OUT / "detection_preview_top200.json").write_text(json.dumps(preview, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "completed", "detection_count": len(features),
                      "per_polarization": {key: value["detection_count"] for key, value in per_pol.items()},
                      "geojson": stats["geojson"], "statistics": str((OUT / "detection_statistics.json").resolve()),
                      "preview_input": str((OUT / "detection_preview_top200.json").resolve())}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
