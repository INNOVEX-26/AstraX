"""Generate a labelled synthetic SAR-style raster pack for software testing.

This is not Sentinel-1, LS-SSDD, real vessel scattering data, or an accuracy
benchmark. It is intended for raster/annotation/UI/CFAR smoke tests only.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.transform import from_origin

VERSION = "astrax-synthetic-sar-pack-v1"
TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32644", always_xy=True)
TO_WGS84 = Transformer.from_crs("EPSG:32644", "EPSG:4326", always_xy=True)


def _split(index: int, scenes: int) -> str:
    train = max(1, round(scenes * 0.70))
    valid = max(1, round(scenes * 0.15))
    if train + valid >= scenes:
        train, valid = scenes - 2, 1
    return "train" if index < train else "val" if index < train + valid else "test"


def _write_voc(path: Path, image_name: str, size: int, boxes: list[list[int]]) -> None:
    root = ET.Element("annotation")
    ET.SubElement(root, "folder").text = "synthetic_demo_pack"
    ET.SubElement(root, "filename").text = image_name
    ET.SubElement(root, "source").text = "SYNTHETIC ONLY - not Sentinel-1"
    dimensions = ET.SubElement(root, "size")
    for key, value in (("width", size), ("height", size), ("depth", 2)):
        ET.SubElement(dimensions, key).text = str(value)
    for x0, y0, x1, y1 in boxes:
        obj = ET.SubElement(root, "object")
        ET.SubElement(obj, "name").text = "ship"
        ET.SubElement(obj, "difficult").text = "0"
        bounds = ET.SubElement(obj, "bndbox")
        for key, value in (("xmin", x0 + 1), ("ymin", y0 + 1), ("xmax", x1), ("ymax", y1)):
            ET.SubElement(bounds, key).text = str(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _write_yolo(path: Path, boxes: list[list[int]], size: int) -> None:
    rows = []
    for x0, y0, x1, y1 in boxes:
        rows.append(
            f"0 {((x0+x1)/2/size):.8f} {((y0+y1)/2/size):.8f} "
            f"{((x1-x0)/size):.8f} {((y1-y0)/size):.8f}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _make_preview(vv: np.ndarray, boxes: list[list[int]], path: Path) -> None:
    low, high = np.percentile(vv, [2, 99.5])
    if high <= low:
        high = low + 1.0
    gray = np.clip((vv - low) / (high - low), 0, 1)
    image = Image.fromarray(np.rint(gray * 255).astype(np.uint8), mode="L").convert("RGB")
    draw = ImageDraw.Draw(image)
    for index, (x0, y0, x1, y1) in enumerate(boxes, 1):
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 165, 35), width=2)
        draw.text((x0 + 2, max(20, y0 - 12)), f"C{index}", fill=(255, 220, 120))
    draw.rectangle((0, 0, image.width, 18), fill=(12, 24, 38))
    draw.text((7, 4), "SYNTHETIC SAR-STYLE DATA | NOT SENTINEL-1", fill=(130, 220, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def create_pack(output_dir: str | Path, scenes: int = 6, size: int = 512, seed: int = 20261124) -> dict:
    if not 3 <= scenes <= 100:
        raise ValueError("scenes must be between 3 and 100")
    if not 128 <= size <= 4096:
        raise ValueError("size must be between 128 and 4096 pixels")
    root = Path(output_dir).expanduser().resolve()
    rasters, previews = root / "rasters", root / "previews"
    voc, coco_dir = root / "annotations" / "voc", root / "annotations" / "coco"
    labels, images = root / "labels", root / "images"
    for folder in (rasters, previews, voc, coco_dir, labels):
        folder.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        (labels / split).mkdir(parents=True, exist_ok=True)
        (images / split).mkdir(parents=True, exist_ok=True)

    catalog = []
    coco = {
        "info": {"description": "Generated synthetic SAR-style smoke-test pack", "version": VERSION,
                 "data_provenance": "SYNTHETIC", "warning": "Not Sentinel-1 and not LS-SSDD."},
        "licenses": [], "images": [], "annotations": [],
        "categories": [{"id": 1, "name": "ship", "supercategory": "vessel"}],
    }
    start = datetime(2026, 11, 18, 8, 30, tzinfo=timezone.utc)
    target_total = 0

    for index in range(scenes):
        number = index + 1
        scene_id = f"GN-SYNTH-SCENE-{number:03d}"
        split = _split(index, scenes)
        rng = np.random.default_rng(seed + number * 997)
        vv = rng.exponential(scale=0.045, size=(size, size)).astype(np.float32)
        vh = rng.exponential(scale=0.025, size=(size, size)).astype(np.float32)
        boxes = []
        target_count = int(rng.integers(3, 6))
        for _ in range(target_count):
            margin = max(24, size // 12)
            cx = int(rng.integers(margin, size - margin))
            cy = int(rng.integers(margin, size - margin))
            length = int(rng.integers(max(16, size // 30), max(24, size // 14)))
            thickness = int(rng.integers(3, 7))
            angle = float(rng.uniform(-0.8, 0.8))
            yy, xx = np.ogrid[:size, :size]
            dx, dy = xx - cx, yy - cy
            along = dx * np.cos(angle) + dy * np.sin(angle)
            across = -dx * np.sin(angle) + dy * np.cos(angle)
            mask = (np.abs(along) <= length / 2) & (np.abs(across) <= thickness / 2)
            vv[mask] = rng.uniform(2.8, 7.5, size=int(mask.sum())).astype(np.float32)
            vh[mask] = rng.uniform(0.65, 2.1, size=int(mask.sum())).astype(np.float32)
            half_x = abs(np.cos(angle)) * length / 2 + abs(np.sin(angle)) * thickness / 2 + 2
            half_y = abs(np.sin(angle)) * length / 2 + abs(np.cos(angle)) * thickness / 2 + 2
            boxes.append([
                max(0, int(np.floor(cx - half_x))), max(0, int(np.floor(cy - half_y))),
                min(size, int(np.ceil(cx + half_x))), min(size, int(np.ceil(cy + half_y))),
            ])

        lon, lat = 80.20 + 0.045 * (index % 4), 12.95 + 0.035 * (index // 2)
        center_x, center_y = TO_UTM.transform(lon, lat)
        pixel_m = 10.0
        affine = from_origin(center_x - size * pixel_m / 2, center_y + size * pixel_m / 2, pixel_m, pixel_m)
        acquired = start + timedelta(hours=7 * index)
        raster_path = rasters / f"{scene_id}.tif"
        with rasterio.open(
            raster_path, "w", driver="GTiff", width=size, height=size, count=2,
            dtype="float32", crs="EPSG:32644", transform=affine,
            compress="deflate", predictor=3,
        ) as raster:
            raster.write(vv, 1)
            raster.write(vh, 2)
            raster.set_band_description(1, "Sigma0_VV_SYNTHETIC")
            raster.set_band_description(2, "Sigma0_VH_SYNTHETIC")
            raster.update_tags(
                DATA_PROVENANCE="SYNTHETIC", SYNTHETIC_ONLY="YES", GENERATOR=VERSION,
                SCENE_ID=scene_id, ACQUISITION_TIME_UTC=acquired.isoformat(),
                POLARIZATIONS="VV,VH", PIXEL_SPACING_M="10",
                DISCLAIMER="Artificial speckle-like field and geometric targets; not Sentinel-1 or physical scattering data.",
            )

        preview = previews / f"{scene_id}.png"
        _make_preview(vv, boxes, preview)
        image_name = f"{scene_id}.png"
        (images / split / image_name).write_bytes(preview.read_bytes())
        _write_voc(voc / f"{scene_id}.xml", image_name, size, boxes)
        label_file = labels / f"{scene_id}.txt"
        _write_yolo(label_file, boxes, size)
        (labels / split / label_file.name).write_text(label_file.read_text(encoding="utf-8"), encoding="utf-8")

        image_id = number
        coco["images"].append({
            "id": image_id, "file_name": f"images/{split}/{image_name}", "width": size,
            "height": size, "raster_file": f"rasters/{raster_path.name}",
            "scene_id": scene_id, "data_provenance": "SYNTHETIC",
        })
        target_rows = []
        for target_index, (x0, y0, x1, y1) in enumerate(boxes, 1):
            coco["annotations"].append({
                "id": len(coco["annotations"]) + 1, "image_id": image_id, "category_id": 1,
                "bbox": [x0, y0, x1 - x0, y1 - y0],
                "area": (x1 - x0) * (y1 - y0), "iscrowd": 0, "segmentation": [],
            })
            px, py = affine * ((x0 + x1) / 2, (y0 + y1) / 2)
            target_lon, target_lat = TO_WGS84.transform(px, py)
            target_rows.append({
                "target_id": f"{scene_id}-TARGET-{target_index:02d}",
                "bbox_xyxy_pixels": [x0, y0, x1, y1],
                "latitude": round(float(target_lat), 7), "longitude": round(float(target_lon), 7),
                "class_name": "ship", "data_provenance": "SYNTHETIC",
            })
        target_total += len(boxes)
        catalog.append({
            "scene_id": scene_id, "split": split, "raster_file": f"rasters/{raster_path.name}",
            "preview_file": f"previews/{preview.name}", "image_file": f"images/{split}/{image_name}",
            "voc_annotation": f"annotations/voc/{scene_id}.xml",
            "yolo_annotation": f"labels/{scene_id}.txt",
            "acquisition_time_utc": acquired.isoformat(), "crs": "EPSG:32644",
            "pixel_spacing_m": pixel_m, "width": size, "height": size,
            "band_names": ["Sigma0_VV_SYNTHETIC", "Sigma0_VH_SYNTHETIC"],
            "target_count": len(boxes), "targets": target_rows, "data_provenance": "SYNTHETIC",
        })

    (coco_dir / "instances.json").write_text(json.dumps(coco, indent=2) + "\n", encoding="utf-8")
    (root / "scene_index.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    fields = ["scene_id", "split", "raster_file", "preview_file", "image_file",
              "voc_annotation", "yolo_annotation", "acquisition_time_utc", "crs",
              "pixel_spacing_m", "width", "height", "target_count", "data_provenance"]
    with (root / "scene_index.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in catalog:
            writer.writerow({key: row[key] for key in fields})
    (root / "dataset.yaml").write_text(
        "path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
        "nc: 1\nnames: ['ship']\n# SYNTHETIC ONLY - not LS-SSDD or Sentinel-1.\n",
        encoding="utf-8",
    )
    split_counts = {name: sum(row["split"] == name for row in catalog) for name in ("train", "val", "test")}
    manifest = {
        "manifest_version": 1, "generator": VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "data_provenance": "SYNTHETIC", "scene_count": scenes,
        "target_annotation_count": target_total, "image_size_pixels": [size, size],
        "raster_format": "GeoTIFF Float32, two artificial channels labelled VV/VH style",
        "annotation_formats": ["Pascal VOC XML", "YOLO TXT", "COCO JSON"],
        "split_counts": split_counts,
        "files": ["rasters/*.tif", "previews/*.png", "images/{train,val,test}/*.png",
                  "annotations/voc/*.xml", "annotations/coco/instances.json",
                  "labels/*.txt", "labels/{train,val,test}/*.txt", "scene_index.json",
                  "scene_index.csv", "dataset.yaml"],
        "not_a_replacement_for": ["Original Sentinel-1 SAFE/GRD data",
            "LS-SSDD or an independently sourced labelled dataset",
            "A trained, independently evaluated, licensed SAR model checkpoint"],
        "limitations": ["Targets are geometric intensity primitives, not physical vessel scattering.",
            "Labels are generated from target geometry, not expert annotations.",
            "Train/validation/test splits are for pipeline smoke tests only.",
            "No precision, recall, F1, false-alarm, or operational performance claims are supported."],
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (root / "README.md").write_text(
        "# Synthetic SAR-style smoke-test pack\n\n"
        "SYNTHETIC ONLY. This pack contains artificial two-band GeoTIFFs, bright geometric "
        "target primitives, previews, and machine-readable labels. It is not Sentinel-1, "
        "not LS-SSDD, and is not a model-accuracy dataset.\n\n"
        "Inspect one raster with: python -m person1_app.cli inspect --input rasters/GN-SYNTH-SCENE-001.tif\n"
        "Run a CFAR smoke test with: python -m person1_app.cli detect --input "
        "rasters/GN-SYNTH-SCENE-001.tif --band 1 --output outputs/detections/synthetic.json\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("data/synthetic_demo_pack"))
    parser.add_argument("--scenes", type=int, default=6)
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--seed", type=int, default=20261124)
    args = parser.parse_args()
    manifest = create_pack(args.output_dir, scenes=args.scenes, size=args.size, seed=args.seed)
    print(f"Generated {manifest['scene_count']} SYNTHETIC scenes and {manifest['target_annotation_count']} labels.")
    print(f"Train/val/test scenes: {manifest['split_counts']}")
    print(f"Manifest: {(args.output_dir.expanduser().resolve() / 'manifest.json')}")
    print("WARNING: These fixtures are not Sentinel-1, LS-SSDD, real vessels, or an accuracy benchmark.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
