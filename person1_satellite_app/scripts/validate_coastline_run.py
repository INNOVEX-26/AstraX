"""Validate a paired VV/VH shoreline screening output and shared mask."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio


CLASSES = ("LAND", "SHORELINE_ZONE", "OPEN_WATER", "UNCLASSIFIED", "OUTSIDE_RASTER")


def validate_pair(raster_path: Path, mask_path: Path, pairs: dict[str, tuple[Path, Path]]) -> dict:
    result = {"raster": str(raster_path.resolve()), "mask": str(mask_path.resolve()), "polarizations": {}, "errors": []}
    with rasterio.open(raster_path) as raster, rasterio.open(mask_path) as mask:
        result["raster_metadata"] = {"width": raster.width, "height": raster.height,
                                     "crs": raster.crs.to_string() if raster.crs else None,
                                     "transform": list(raster.transform)}
        result["mask_metadata"] = {"width": mask.width, "height": mask.height,
                                   "crs": mask.crs.to_string() if mask.crs else None,
                                   "transform": list(mask.transform), "nodata": mask.nodata,
                                   "descriptions": list(mask.descriptions), "tags": mask.tags()}
        aligned = (raster.width, raster.height, raster.crs, raster.transform) == (
            mask.width, mask.height, mask.crs, mask.transform
        )
        result["mask_aligned"] = aligned
        if not aligned:
            result["errors"].append("Mask dimensions, CRS, or affine transform differ from input raster")
        unique, counts = np.unique(mask.read(1), return_counts=True)
        result["mask_value_counts"] = {str(int(k)): int(v) for k, v in zip(unique, counts)}
        unexpected = sorted(set(int(x) for x in unique) - {0, 1, 2, 255})
        result["mask_values_valid"] = not unexpected
        result["unexpected_mask_values"] = unexpected
        if unexpected:
            result["errors"].append(f"Unexpected mask class values: {unexpected}")
    for polarization, (source_path, screened_path) in pairs.items():
        source = json.loads(source_path.read_text(encoding="utf-8"))
        screened = json.loads(screened_path.read_text(encoding="utf-8"))
        before, after = source.get("detections", []), screened.get("detections", [])
        preserved = len(before) == len(after) and all(
            {key: value for key, value in annotated.items() if key != "coastal_screening"} == original
            for original, annotated in zip(before, after)
        )
        ids_before = [item.get("detection_id") for item in before]
        ids_after = [item.get("detection_id") for item in after]
        id_occurrences_once = Counter(ids_before) == Counter(ids_after)
        labels = [item.get("coastal_screening", {}).get("classification") for item in after]
        counts = Counter(labels)
        count_summary = {name: int(counts.get(name, 0)) for name in CLASSES}
        summary_matches = all(
            screened.get("coastal_screening", {}).get("summary", {}).get(name) == count_summary[name]
            for name in CLASSES
        ) and screened.get("coastal_screening", {}).get("summary", {}).get("total_detections") == len(before)
        all_classified = len(labels) == len(before) and all(name in CLASSES for name in labels)
        item = {"source_report": str(source_path.resolve()), "screened_report": str(screened_path.resolve()),
                "input_count": len(before), "output_count": len(after), "class_counts": count_summary,
                "all_detections_preserved_once": preserved and id_occurrences_once,
                "original_fields_unchanged": preserved, "summary_matches": summary_matches,
                "all_detections_have_known_class": all_classified,
                "invalid_geometry_count": sum(bool(x.get("coastal_screening", {}).get("geometry_warnings")) for x in after),
                "mask_reused": screened.get("coastal_screening", {}).get("mask_generation", {}).get("reused", False)}
        result["polarizations"][polarization] = item
        if not item["all_detections_preserved_once"]:
            result["errors"].append(f"{polarization}: detections were lost, duplicated, or original fields changed")
        if not item["summary_matches"] or not item["all_detections_have_known_class"]:
            result["errors"].append(f"{polarization}: classifications or summary counts are inconsistent")
    result["valid"] = not result["errors"]
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--mask", type=Path, required=True)
    parser.add_argument("--vv-input", type=Path, required=True)
    parser.add_argument("--vv-screened", type=Path, required=True)
    parser.add_argument("--vh-input", type=Path, required=True)
    parser.add_argument("--vh-screened", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = validate_pair(args.raster, args.mask,
                           {"VV": (args.vv_input, args.vv_screened), "VH": (args.vh_input, args.vh_screened)})
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "screening_validation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for polarization, summary in report["polarizations"].items():
        (args.output_dir / f"{polarization.lower()}_screening_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
