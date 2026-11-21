"""Blockwise pixel and metadata comparison for the Candidate B TIFF pair."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compare(native: Path, derivative: Path, block_size: int = 512) -> dict:
    report = {"native_path": str(native.resolve()), "derivative_path": str(derivative.resolve()),
              "native_sha256": sha256(native), "derivative_sha256": sha256(derivative),
              "block_size": block_size, "bands": [], "metadata_equal": False,
              "pixel_equal": False, "equivalent": False}
    with rasterio.open(native) as a, rasterio.open(derivative) as b:
        fields = {
            "width_equal": a.width == b.width,
            "height_equal": a.height == b.height,
            "band_count_equal": a.count == b.count,
            "crs_equal": a.crs == b.crs,
            "transform_equal": a.transform == b.transform,
            "dtypes_equal": a.dtypes == b.dtypes,
            "nodata_values_equal": a.nodatavals == b.nodatavals,
        }
        report["native_metadata"] = {"width": a.width, "height": a.height, "count": a.count,
                                     "crs": a.crs.to_string() if a.crs else None,
                                     "transform": list(a.transform), "dtypes": list(a.dtypes),
                                     "nodatavals": list(a.nodatavals), "descriptions": list(a.descriptions)}
        report["derivative_metadata"] = {"width": b.width, "height": b.height, "count": b.count,
                                         "crs": b.crs.to_string() if b.crs else None,
                                         "transform": list(b.transform), "dtypes": list(b.dtypes),
                                         "nodatavals": list(b.nodatavals), "descriptions": list(b.descriptions)}
        report["metadata_checks"] = fields
        report["band_descriptions_equal"] = a.descriptions == b.descriptions
        report["band_descriptions_note"] = (
            None if report["band_descriptions_equal"] else
            "Descriptive band metadata differs; native descriptions are "
            f"{list(a.descriptions)!r}, derivative descriptions are {list(b.descriptions)!r}."
        )
        report["metadata_equal"] = all(fields.values())
        if a.width != b.width or a.height != b.height or a.count != b.count:
            report["error"] = "Raster dimensions or band count differ; pixel scan not comparable."
            return report
        pixel_equal = True
        total_valid = [0] * a.count
        for band in range(1, a.count + 1):
            mismatch_count = 0
            mask_mismatch_count = 0
            max_abs_difference = 0.0
            for row in range(0, a.height, block_size):
                for col in range(0, a.width, block_size):
                    window = Window(col, row, min(block_size, a.width-col), min(block_size, a.height-row))
                    av = a.read(band, window=window)
                    bv = b.read(band, window=window)
                    am = a.read_masks(band, window=window) != 0
                    bm = b.read_masks(band, window=window) != 0
                    mask_mismatch_count += int(np.count_nonzero(am != bm))
                    valid = am & bm
                    total_valid[band - 1] += int(valid.sum())
                    if np.issubdtype(av.dtype, np.floating) or np.issubdtype(bv.dtype, np.floating):
                        equal = (av == bv) | (np.isnan(av) & np.isnan(bv))
                        comparable = valid
                        if np.any(comparable & ~equal):
                            delta = np.abs(av[comparable & ~equal].astype(np.float64) - bv[comparable & ~equal].astype(np.float64))
                            finite_delta = delta[np.isfinite(delta)]
                            if finite_delta.size:
                                max_abs_difference = max(max_abs_difference, float(finite_delta.max()))
                    else:
                        equal = av == bv
                    mismatch_count += int(np.count_nonzero(valid & ~equal))
            band_equal = mismatch_count == 0 and mask_mismatch_count == 0
            pixel_equal &= band_equal
            report["bands"].append({"band": band, "dtype_native": a.dtypes[band-1],
                                    "dtype_derivative": b.dtypes[band-1],
                                    "valid_pixels_compared": total_valid[band-1],
                                    "value_mismatches": mismatch_count,
                                    "mask_mismatches": mask_mismatch_count,
                                    "max_abs_difference": max_abs_difference,
                                    "equal": band_equal})
        report["pixel_equal"] = pixel_equal
        report["equivalent"] = report["metadata_equal"] and pixel_equal
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--derivative", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--block-size", type=int, default=512)
    args = parser.parse_args()
    if args.block_size < 1:
        parser.error("--block-size must be positive")
    result = compare(args.native, args.derivative, args.block_size)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["equivalent"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
