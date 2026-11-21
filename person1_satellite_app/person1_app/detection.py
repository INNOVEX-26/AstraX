from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from .cfar import CFARConfig, detect_cfar
from .tiling import Tile
from .yolo_adapter import YoloDetector
from .snap import assert_snap_output_complete


def _polarization_name(dataset, band: int) -> str:
    description = dataset.descriptions[band - 1] if dataset.descriptions else None
    tags = dataset.tags(band)
    declared = " ".join([description or "", *tags.keys(), *tags.values()])
    match = re.search(r"(?<![A-Z])(VV|VH|HH|HV)(?![A-Z])", declared.upper())
    return match.group(1) if match else f"BAND_{band}"


def _bbox_to_geo(transform, bbox: list[int]) -> dict[str, Any]:
    x0, y0, x1, y1 = bbox
    if len(bbox) != 4 or x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0:
        raise ValueError("bbox must be an ordered, non-empty pixel box")
    if not np.all(np.isfinite(tuple(transform)[:6])) or transform.a * transform.e - transform.b * transform.d == 0:
        raise ValueError("Raster affine transform is invalid")
    corners = [transform * (x0, y0), transform * (x1, y0), transform * (x1, y1), transform * (x0, y1)]
    if not np.isfinite(corners).all():
        raise ValueError("Raster affine transform produced invalid coordinates")
    xs, ys = zip(*corners)
    cx, cy = transform * ((x0 + x1) / 2, (y0 + y1) / 2)
    result = {
        "center_x": float(cx), "center_y": float(cy),
        "bbox_map": [float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys))],
    }
    result["map_corners"] = [[float(x), float(y)] for x, y in corners]
    return result


def _wgs84_polygon(crs, map_corners) -> dict[str, Any]:
    from rasterio.warp import transform as warp_transform

    if crs is None:
        return None
    xs, ys = zip(*map_corners)
    try:
        lons, lats = warp_transform(crs, "EPSG:4326", list(xs), list(ys))
    except Exception as exc:
        raise ValueError("Unable to transform detection footprint to WGS84") from exc
    ring = [[float(lon), float(lat)] for lon, lat in zip(lons, lats)]
    if len(ring) != 4 or not np.isfinite(ring).all() or any(not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in ring):
        raise ValueError("Detection footprint has invalid WGS84 coordinates")
    ring.append(ring[0].copy())
    area = sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(4))
    if area == 0:
        raise ValueError("Detection footprint polygon is degenerate")
    return {"type": "Polygon", "coordinates": [ring]}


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
    assert_snap_output_complete(source)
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
        polarization = _polarization_name(ds, band)
        stride = tile_size - overlap
        rows = list(range(0, max(ds.height - tile_size, 0) + 1, stride))
        cols = list(range(0, max(ds.width - tile_size, 0) + 1, stride))
        last_y, last_x = max(ds.height - tile_size, 0), max(ds.width - tile_size, 0)
        if not rows or rows[-1] != last_y:
            rows.append(last_y)
        if not cols or cols[-1] != last_x:
            cols.append(last_x)
        for ri, y0 in enumerate(sorted(set(rows))):
            for ci, x0 in enumerate(sorted(set(cols))):
                y1, x1 = min(y0 + tile_size, ds.height), min(x0 + tile_size, ds.width)
                window = rasterio.windows.Window(x0, y0, x1 - x0, y1 - y0)
                tile_data = ds.read(band, window=window, masked=True).astype(np.float32).filled(np.nan)
                tile = Tile(ri, ci, y0, x0, y1, x1, tile_data)
                local = detect_cfar(tile.image, cfar_config) if detector == "cfar" else yolo.detect(tile.image)
                for raw in local:
                    bx = raw["bbox_px"]
                    # tile-local box -> source-image pixel coordinates
                    gx0, gy0, gx1, gy1 = bx[0] + tile.x0, bx[1] + tile.y0, bx[2] + tile.x0, bx[3] + tile.y0
                    geo = _bbox_to_geo(ds.transform, [gx0, gy0, gx1, gy1])
                    footprint = _wgs84_polygon(ds.crs, geo["map_corners"])
                    geo.pop("map_corners")
                    record = {
                        "detection_id": f"DET-{len(all_detections)+1:06d}",
                        "scene_id": source.stem,
                        "source_file": str(source.resolve()),
                        "band": band,
                        "bbox_px": [gx0, gy0, gx1, gy1],
                        "center_pixel": [(gx0 + gx1) / 2, (gy0 + gy1) / 2],
                        "geolocation": geo,
                        "footprint_geojson": footprint,
                        "crs": ds.crs.to_string() if ds.crs else None,
                        "detector": raw.get("detector", detector.upper()),
                        "confidence": float(raw.get("confidence", 0.0)),
                        "detector_details": raw,
                        "polarization_measurements": {
                            "polarization": polarization,
                            "band_index": band,
                            "peak_intensity": raw.get("peak_intensity"),
                            "background_mean": raw.get("background_mean"),
                            "peak_to_background": raw.get("peak_to_background"),
                            "pixel_count": raw.get("pixel_count"),
                            "intensity_scale": "linear_power" if detector == "cfar" else None,
                        },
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
            with rasterio.open(source) as crop_ds:
                crop_window = rasterio.windows.Window(max(0, x0), max(0, y0),
                    max(0, min(crop_ds.width, x1) - max(0, x0)),
                    max(0, min(crop_ds.height, y1) - max(0, y0)))
                crop = crop_ds.read(band, window=crop_window, masked=True).astype(np.float32).filled(np.nan)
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
        "cfar_config": asdict(cfar_config or CFARConfig()) if detector == "cfar" else None,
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
