"""Create scene-scale land/detection QC and deterministic candidate contact sheets."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageDraw, ImageFont
from rasterio.enums import Resampling


def stretch(data: np.ndarray) -> np.ndarray:
    values = np.asarray(data, dtype=np.float32)
    valid = np.isfinite(values)
    if not valid.any():
        return np.zeros(values.shape, dtype=np.uint8)
    low, high = np.percentile(values[valid], (2, 98))
    if high <= low:
        return np.zeros(values.shape, dtype=np.uint8)
    out = np.clip((values - low) / (high - low), 0, 1) * 255
    out[~valid] = 0
    return out.astype(np.uint8)


def choose_sample(records: list[dict], count: int) -> list[dict]:
    ordered = sorted(records, key=lambda d: (
        int((d.get("detector_details") or {}).get("pixel_count", 0) or 0),
        float((d.get("detector_details") or {}).get("peak_to_background", 0) or 0),
        str(d.get("detection_id", "")),
    ))
    if len(ordered) <= count:
        return ordered
    indices = np.linspace(0, len(ordered) - 1, count, dtype=int)
    return [ordered[i] for i in dict.fromkeys(indices.tolist())]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--mask", type=Path, required=True)
    parser.add_argument("--vv", type=Path, required=True)
    parser.add_argument("--vh", type=Path, required=True)
    parser.add_argument("--vv-crops", type=Path, required=True)
    parser.add_argument("--vh-crops", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sample-count", type=int, default=16)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with rasterio.open(args.raster) as raster, rasterio.open(args.mask) as mask:
        scale = min(1.0, 2400 / max(raster.width, raster.height))
        width, height = max(1, round(raster.width * scale)), max(1, round(raster.height * scale))
        base = raster.read(1, out_shape=(height, width), resampling=Resampling.average, masked=True).filled(np.nan)
        rgba = Image.fromarray(stretch(base), mode="L").convert("RGBA")
        classes = mask.read(1, out_shape=(height, width), resampling=Resampling.nearest)
        color = np.zeros((height, width, 4), dtype=np.uint8)
        color[classes == 1] = (20, 190, 80, 145)       # land
        color[classes == 2] = (255, 155, 0, 190)       # shore zone
        color[classes == 255] = (0, 0, 0, 255)         # no data
        rgba = Image.alpha_composite(rgba, Image.fromarray(color, mode="RGBA"))
        draw = ImageDraw.Draw(rgba)
        for color_rgb, report_path in (((255, 40, 30), args.vv), ((0, 245, 255), args.vh)):
            report = json.loads(report_path.read_text(encoding="utf-8"))
            for record in report["detections"]:
                bbox = record.get("bbox_px")
                if not bbox or len(bbox) != 4:
                    continue
                x0, y0, x1, y1 = [int(round(float(v) * scale)) for v in bbox]
                if 0 <= x0 < width and 0 <= y0 < height:
                    draw.rectangle((x0, y0, min(width-1, max(x0+1, x1)),
                                    min(height-1, max(y0+1, y1))), outline=color_rgb, width=1)
        legend = Image.new("RGBA", (width, 56), (0, 0, 0, 220))
        legend_draw = ImageDraw.Draw(legend)
        legend_draw.text((12, 8), "Candidate B | land: green | shoreline zone: orange | VV: red | VH: cyan | OPEN_WATER is not vessel identity",
                         fill="white", font=ImageFont.load_default())
        canvas = Image.new("RGBA", (width, height + 56), (0, 0, 0, 255))
        canvas.alpha_composite(legend, (0, 0))
        canvas.alpha_composite(rgba, (0, 56))
        canvas.convert("RGB").save(args.output_dir / "land_mask_detection_overlay.png", quality=95)

    sample_index = {}
    for polarization, report_path, crop_dir in (
        ("VV", args.vv, args.vv_crops), ("VH", args.vh, args.vh_crops),
    ):
        report = json.loads(report_path.read_text(encoding="utf-8"))
        for category in ("OPEN_WATER", "SHORELINE_ZONE"):
            candidates = [d for d in report["detections"]
                          if d.get("coastal_screening", {}).get("classification") == category]
            selected = choose_sample(candidates, args.sample_count)
            sample_index[f"{polarization}_{category}"] = [d.get("detection_id") for d in selected]
            columns, cell_w, cell_h = 4, 240, 260
            rows = max(1, math.ceil(len(selected) / columns))
            sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), "#202832")
            draw = ImageDraw.Draw(sheet)
            for position, record in enumerate(selected):
                image_path = crop_dir / f"{record.get('detection_id')}.png"
                if not image_path.is_file():
                    continue
                crop = Image.open(image_path).convert("RGB")
                crop.thumbnail((cell_w - 12, cell_h - 48), Image.Resampling.NEAREST)
                col, row = position % columns, position // columns
                x, y = col * cell_w + (cell_w - crop.width) // 2, row * cell_h + 4
                sheet.paste(crop, (x, y))
                detail = record.get("detector_details") or {}
                label = (f"{record.get('detection_id')} | px={detail.get('pixel_count', '?')}\n"
                         f"P/B={float(detail.get('peak_to_background', 0) or 0):.2f} | {category}")
                draw.text((col * cell_w + 6, row * cell_h + cell_h - 40), label, fill="white",
                          font=ImageFont.load_default())
            sheet.save(args.output_dir / f"{polarization.lower()}_{category.lower()}_contact_sheet.png")
    (args.output_dir / "contact_sheet_sample_ids.json").write_text(
        json.dumps({"selection": "evenly spaced by component pixel count and peak/background among each class",
                    "sample_index": sample_index}, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
