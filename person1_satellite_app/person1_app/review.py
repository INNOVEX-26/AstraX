from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image, ImageDraw, ImageFont


def _bbox_metrics(bbox: list[float]) -> dict[str, float]:
    x0, y0, x1, y1 = map(float, bbox)
    width = max(0.0, x1 - x0)
    height = max(0.0, y1 - y0)
    area = width * height
    aspect = max(width, height) / max(min(width, height), 1e-9)
    return {"width_px": width, "height_px": height, "bbox_area_px": area, "aspect_ratio": aspect}


def assess_detection(record: dict[str, Any]) -> dict[str, Any]:
    """Transparent review-priority heuristic, NOT a ship classifier."""
    confidence = max(0.0, min(1.0, float(record.get("confidence", 0.0) or 0.0)))
    bbox = record.get("bbox_px") or [0, 0, 0, 0]
    m = _bbox_metrics(bbox)
    detector_details = record.get("detector_details") or {}
    ratio = detector_details.get("peak_to_background")
    ratio_score = 0.0 if ratio is None else max(0.0, min(1.0, (float(ratio) - 1.0) / 12.0))
    # Scoring is deliberately conservative and explainable; shape is only a weak prior.
    compactness_prior = 1.0 / (1.0 + max(0.0, m["aspect_ratio"] - 1.0) / 4.0)
    size_prior = 1.0 if 2 <= m["width_px"] <= 80 and 2 <= m["height_px"] <= 80 else 0.65
    score = 100.0 * (0.55 * confidence + 0.30 * ratio_score + 0.10 * compactness_prior + 0.05 * size_prior)
    if score >= 70:
        tier = "PRIORITY_REVIEW"
    elif score >= 45:
        tier = "REVIEW"
    else:
        tier = "LOW_PRIORITY"
    return {
        "review_score": round(score, 2),
        "review_tier": tier,
        "heuristic_components": {
            "detector_confidence": round(confidence, 4),
            "peak_to_background_score": round(ratio_score, 4),
            "compactness_prior": round(compactness_prior, 4),
            "size_prior": round(size_prior, 4),
        },
        "bbox_metrics": m,
        "limitations": "Review-priority heuristic only; it is not a trained ship classifier and does not establish vessel identity, legality, or AIS mismatch.",
    }


def review_report(input_json: str | Path, output_json: str | Path) -> dict:
    source = Path(input_json)
    report = json.loads(source.read_text(encoding="utf-8"))
    detections = report.get("detections", [])
    reviewed = []
    for item in detections:
        reviewed.append({**item, "review_assessment": assess_detection(item)})
    reviewed.sort(key=lambda d: d["review_assessment"]["review_score"], reverse=True)
    summary = {tier: sum(d["review_assessment"]["review_tier"] == tier for d in reviewed)
               for tier in ["PRIORITY_REVIEW", "REVIEW", "LOW_PRIORITY"]}
    out = {**report, "review": {"method": "transparent heuristic v1", "is_ship_classifier": False,
             "summary": summary, "detections": reviewed,
             "warning": "Review priority is not vessel classification. Human validation against imagery is required."}}
    dest = Path(output_json)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def _stretch(array: np.ndarray, low_pct: float = 2, high_pct: float = 98) -> np.ndarray:
    valid = np.isfinite(array)
    if not valid.any():
        return np.zeros(array.shape, dtype=np.uint8)
    low, high = np.percentile(array[valid], [low_pct, high_pct])
    if high <= low:
        return np.zeros(array.shape, dtype=np.uint8)
    scaled = np.clip((array - low) / (high - low), 0, 1)
    scaled[~valid] = 0
    return (scaled * 255).astype(np.uint8)


def create_review_overlay(raster_path: str | Path, detection_json: str | Path, output_image: str | Path,
                          crops_dir: str | Path | None = None, max_side: int = 2400) -> dict:
    """Create a high-visibility review overlay and padded, enlarged evidence crops.

    Small images are enlarged (up to 4x) for readability. Pixel coordinates in
    detection records are not modified; only the rendered preview is scaled.
    """
    raster_path = Path(raster_path)
    report = json.loads(Path(detection_json).read_text(encoding="utf-8"))
    out_path = Path(output_image)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    crop_dir = Path(crops_dir) if crops_dir else out_path.parent / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(raster_path) as ds:
        band = ds.read(1, masked=True).astype(np.float32).filled(np.nan)
        preview = _stretch(band)
        # Upscale small scenes for review, but never exceed max_side or 4x.
        scale = min(4.0, max_side / max(ds.width, ds.height))
        if scale < 1.0:
            scale = max_side / max(ds.width, ds.height)
        out_w = max(1, int(round(ds.width * scale)))
        out_h = max(1, int(round(ds.height * scale)))
        preview_img = Image.fromarray(preview).resize((out_w, out_h), Image.Resampling.NEAREST)
        img = preview_img.convert("RGB")
        draw = ImageDraw.Draw(img)
        detections = report.get("detections", [])
        crop_written = 0
        line_width = max(2, int(round(1 * scale)))
        marker_radius = max(2, int(round(1.5 * scale)))
        try:
            font = ImageFont.load_default(size=max(12, int(round(4 * scale))))
        except TypeError:  # Older Pillow versions do not accept a size argument.
            font = ImageFont.load_default()

        for i, d in enumerate(detections, 1):
            box = d.get("bbox_px")
            if not box or len(box) != 4:
                continue
            px0, py0, px1, py1 = map(float, box)
            # Clamp boxes to the raster, then transform into preview coordinates.
            px0 = min(max(px0, 0), ds.width - 1)
            py0 = min(max(py0, 0), ds.height - 1)
            px1 = min(max(px1, 0), ds.width)
            py1 = min(max(py1, 0), ds.height)
            x0, y0, x1, y1 = [int(round(v * scale)) for v in (px0, py0, px1, py1)]
            x1 = max(x0 + 1, min(x1, out_w - 1))
            y1 = max(y0 + 1, min(y1, out_h - 1))

            # Bright outline plus dark outer edge makes boxes visible on both dark/bright imagery.
            draw.rectangle((x0, y0, x1, y1), outline=(0, 0, 0), width=line_width + 2)
            draw.rectangle((x0, y0, x1, y1), outline=(255, 70, 30), width=line_width)
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            # Small crosshair, kept smaller than the box so it does not hide its edges.
            draw.line((cx-marker_radius, cy, cx+marker_radius, cy), fill=(255, 255, 0), width=2)
            draw.line((cx, cy-marker_radius, cx, cy+marker_radius), fill=(255, 255, 0), width=2)
            draw.ellipse((cx-2, cy-2, cx+2, cy+2), fill=(255, 255, 0))

            label = f"{d.get('detection_id', f'DET-{i:06d}')} | {float(d.get('confidence', 0)):.2f}"
            tb = draw.textbbox((0, 0), label, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            pad = max(3, int(3 * scale))
            # Prefer above box; if that clips, place below. Clamp to image boundaries.
            label_y = y0 - th - 2 * pad
            if label_y < 0:
                label_y = y1 + pad
            label_y = min(max(0, label_y), max(0, out_h - th - 2 * pad))
            label_x = min(max(0, x0), max(0, out_w - tw - 2 * pad))
            draw.rectangle((label_x, label_y, label_x + tw + 2*pad, label_y + th + 2*pad),
                          fill=(0, 0, 0))
            draw.text((label_x + pad, label_y + pad), label, fill=(255, 255, 0), font=font)

            # Evidence crop: add context around the candidate and enlarge for inspection.
            bx0, by0, bx1, by1 = map(int, (px0, py0, px1, py1))
            bw, bh = max(1, bx1-bx0), max(1, by1-by0)
            margin = max(12, int(round(max(bw, bh) * 2.0)))
            cx0, cy0 = max(0, bx0-margin), max(0, by0-margin)
            cx1, cy1 = min(ds.width, bx1+margin), min(ds.height, by1+margin)
            crop = band[cy0:cy1, cx0:cx1]
            if crop.size:
                crop_img = Image.fromarray(_stretch(crop)).convert("RGB")
                # Aim for a useful crop size; nearest-neighbour preserves SAR pixel structure.
                factor = max(1, min(16, 256 // max(1, max(crop_img.size))))
                if factor > 1:
                    crop_img = crop_img.resize((crop_img.width*factor, crop_img.height*factor),
                                              Image.Resampling.NEAREST)
                crop_draw = ImageDraw.Draw(crop_img)
                local_box = ((bx0-cx0)*factor, (by0-cy0)*factor,
                            max((bx1-cx0)*factor, (bx0-cx0)*factor+1),
                            max((by1-cy0)*factor, (by0-cy0)*factor+1))
                crop_draw.rectangle(local_box, outline=(255, 70, 30), width=max(2, factor))
                crop_file = crop_dir / f"{d.get('detection_id', f'DET-{i:06d}')}.png"
                crop_img.save(crop_file)
                crop_written += 1
        img.save(out_path)

    return {"status": "completed", "overlay": str(out_path.resolve()),
            "overlay_dimensions": [out_w, out_h], "preview_scale": scale,
            "detection_count": len(detections), "evidence_crops_written": crop_written,
            "crops_dir": str(crop_dir.resolve()),
            "warning": "Boxes mark algorithmic candidates; they are not confirmed ships."}
