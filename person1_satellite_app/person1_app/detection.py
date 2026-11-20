from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from .cfar import CFARConfig, detect_cfar
from .tiling import iter_tiles
from .yolo_adapter import YoloDetector


def _bbox_to_geo(transform, bbox: list[int]) -> dict[str, Any]:
    x0, y0, x1, y1 = bbox
    corners = [transform * (x0, y0), transform * (x1, y0), transform * (x1, y1), transform * (x0, y1)]
    xs, ys = zip(*corners)
    cx, cy = transform * ((x0 + x1) / 2, (y0 + y1) / 2)
    result = {
        "center_x": float(cx), "center_y": float(cy),
        "bbox_map": [float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))],
    }
    return result


def detect_raster(
    input_path: str | Path,
    output_json: str | Path,
    detector: str = "cfar",
    band: int = 1,
    tile_size: int = 1024,
    overlap: int = 128,
    weights: str | Path | None = None,
    confidence: float = 0.25,
    cfar_config: CFARConfig | None = None,
    evidence_dir: str | Path | None = None,
) -> dict:
    """Run detection on a georeferenced raster, writing a portable JSON report."""
    source = Path(input_path)
    if not source.exists():
        raise FileNotFoundError(source)
    if detector not in {"cfar", "yolo"}:
        raise ValueError("detector must be cfar or yolo")
    if tile_size <= 0 or overlap < 0 or overlap >= tile_size:
        raise ValueError("tile_size/overlap configuration is invalid")
    yolo = None
    if detector == "yolo":
        if weights is None:
            raise ValueError("YOLO detector requires --weights")
        yolo = YoloDetector(weights, confidence=confidence)
    output = Path(output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence_path = Path(evidence_dir) if evidence_dir else None
    if evidence_path:
        evidence_path.mkdir(parents=True, exist_ok=True)
    all_detections = []
    with rasterio.open(source) as ds:
        if band < 1 or band > ds.count:
            raise ValueError(f"Band {band} invalid; raster has {ds.count} band(s)")
        arr = ds.read(band, masked=True).astype(np.float32).filled(np.nan)
        for tile in iter_tiles(arr, tile_size=tile_size, overlap=overlap):
            local = detect_cfar(tile.image, cfar_config) if detector == "cfar" else yolo.detect(tile.image)
            for raw in local:
                bx = raw["bbox_px"]
                # tile-local box -> source-image pixel coordinates
                gx0, gy0, gx1, gy1 = bx[0] + tile.x0, bx[1] + tile.y0, bx[2] + tile.x0, bx[3] + tile.y0
                geo = _bbox_to_geo(ds.transform, [gx0, gy0, gx1, gy1])
                record = {
                    "detection_id": f"DET-{len(all_detections)+1:06d}",
                    "scene_id": source.stem,
                    "source_file": str(source.resolve()),
                    "band": band,
                    "bbox_px": [gx0, gy0, gx1, gy1],
                    "center_pixel": [(gx0 + gx1) / 2, (gy0 + gy1) / 2],
                    "geolocation": geo,
                    "crs": ds.crs.to_string() if ds.crs else None,
                    "detector": raw.get("detector", detector.upper()),
                    "confidence": float(raw.get("confidence", 0.0)),
                    "detector_details": raw,
                }
                if ds.crs:
                    from rasterio.warp import transform as warp_transform
                    lon, lat = warp_transform(ds.crs, "EPSG:4326", [geo["center_x"]], [geo["center_y"]])
                    record["latitude"] = float(lat[0])
                    record["longitude"] = float(lon[0])
                else:
                    record["latitude"] = None
                    record["longitude"] = None
                all_detections.append(record)
    all_detections = _nms(all_detections, iou_threshold=0.45)
    # Reassign stable IDs after overlap suppression.
    for index, record in enumerate(all_detections, 1):
        record["detection_id"] = f"DET-{index:06d}"
        if evidence_path:
            x0, y0, x1, y1 = record["bbox_px"]
            crop = arr[max(0, y0):min(ds.height, y1), max(0, x0):min(ds.width, x1)]
            if crop.size:
                crop_file = evidence_path / f"{record['detection_id']}.npy"
                np.save(crop_file, crop)
                record["evidence_crop"] = str(crop_file.resolve())
    report = {
        "status": "completed",
        "input": str(source.resolve()),
        "detector": detector,
        "band": band,
        "tile_size": tile_size,
        "overlap": overlap,
        "detection_count": len(all_detections),
        "detections": all_detections,
    }
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def _iou(a: list[int], b: list[int]) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0, x1 - x0) * max(0, y1 - y0)
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


def _nms(records: list[dict], iou_threshold: float = 0.45) -> list[dict]:
    """Suppress duplicated tile detections, preserving the highest confidence."""
    ordered = sorted(records, key=lambda r: r.get("confidence", 0.0), reverse=True)
    kept = []
    for candidate in ordered:
        if any(_iou(candidate["bbox_px"], previous["bbox_px"]) > iou_threshold for previous in kept):
            continue
        kept.append(candidate)
    return kept
