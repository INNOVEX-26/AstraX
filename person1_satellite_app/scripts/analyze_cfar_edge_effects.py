"""Compare the real-scene CFAR baseline with zero tile overlap and inspect clutter diagnostics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import rasterio


def points(report: dict) -> np.ndarray:
    rows = []
    for item in report.get("detections", []):
        center = item.get("center_pixel")
        if center is None and item.get("bbox_px"):
            x0, y0, x1, y1 = item["bbox_px"]
            center = [(x0 + x1) / 2, (y0 + y1) / 2]
        if center and len(center) == 2:
            rows.append([float(center[0]), float(center[1])])
    return np.asarray(rows, dtype=np.float64).reshape((-1, 2))


def nearest_distances(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    if not len(left) or not len(right):
        return np.full((len(left),), np.inf)
    return np.sqrt(((left[:, None, :] - right[None, :, :]) ** 2).sum(axis=2)).min(axis=1)


def near_grid_edge(values: np.ndarray, size: int, tile_size: int, overlap: int, radius: int) -> int:
    stride = tile_size - overlap
    origins = list(range(0, max(size - tile_size, 0) + 1, stride))
    last = max(size - tile_size, 0)
    if not origins or origins[-1] != last:
        origins.append(last)
    positions = values[:, 0]
    edge_distances = []
    for origin in origins:
        if origin > 0:
            edge_distances.append(np.abs(positions - origin))
        end = min(origin + tile_size, size)
        if end < size:
            edge_distances.append(np.abs(positions - end))
    if not edge_distances:
        return 0
    return int((np.min(np.vstack(edge_distances), axis=0) < radius).sum())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--cfar-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tile-size", type=int, default=1024)
    parser.add_argument("--baseline-overlap", type=int, default=128)
    parser.add_argument("--edge-radius", type=int, default=8)
    args = parser.parse_args()

    with rasterio.open(args.raster) as dataset:
        metadata = {"width": dataset.width, "height": dataset.height, "count": dataset.count,
                    "crs": dataset.crs.to_string() if dataset.crs else None,
                    "nodata": dataset.nodata, "valid_pixels_per_band": []}
        for band in range(1, dataset.count + 1):
            metadata["valid_pixels_per_band"].append(int(dataset.read_masks(band).astype(bool).sum()))

    results = {"raster": str(args.raster.resolve()), "raster_metadata": metadata,
               "edge_radius_px": args.edge_radius, "polarizations": {},
               "interpretation": [
                   "No-data is absent when nodata is null and the GDAL mask marks every pixel valid; masking behavior remains covered by synthetic tests.",
                   "Candidate changes between overlap settings are tile-sensitivity diagnostics, not precision evidence.",
                   "Candidates are labeled near a tile boundary by location only; no false or missed target label is inferred.",
               ]}
    for pol in ("vv", "vh"):
        baseline_path = args.cfar_dir / f"baseline_reference_{pol}.json"
        zero_path = args.cfar_dir / f"overlap0_{pol}.json"
        baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
        zero = json.loads(zero_path.read_text(encoding="utf-8"))
        a, b = points(baseline), points(zero)
        d_ab = nearest_distances(a, b)
        d_ba = nearest_distances(b, a)
        source_details = [d.get("detector_details") or {} for d in baseline.get("detections", [])]
        ratios = np.asarray([float(d["peak_to_background"]) for d in source_details
                             if d.get("peak_to_background") is not None and np.isfinite(float(d["peak_to_background"]))])
        sizes = np.asarray([int(d["pixel_count"]) for d in source_details if d.get("pixel_count") is not None])
        # Edge counts use independent x/y coordinates against each tile grid.
        x_counts = {"overlap_128": near_grid_edge(a, metadata["width"], args.tile_size,
                                                    args.baseline_overlap, args.edge_radius),
                    "overlap_0": near_grid_edge(b, metadata["width"], args.tile_size, 0, args.edge_radius)}
        y_counts = {"overlap_128": near_grid_edge(a[:, ::-1], metadata["height"], args.tile_size,
                                                    args.baseline_overlap, args.edge_radius),
                    "overlap_0": near_grid_edge(b[:, ::-1], metadata["height"], args.tile_size, 0,
                                                 args.edge_radius)}
        results["polarizations"][pol.upper()] = {
            "baseline_overlap": int(baseline.get("overlap", args.baseline_overlap)),
            "zero_overlap": int(zero.get("overlap", 0)),
            "candidate_counts": {"overlap_128": len(a), "overlap_0": len(b), "difference": len(b)-len(a)},
            "nearest_center_match_within_1px": {"baseline_to_zero": int((d_ab <= 1).sum()),
                                                   "zero_to_baseline": int((d_ba <= 1).sum())},
            "nearest_center_match_within_2px": {"baseline_to_zero": int((d_ab <= 2).sum()),
                                                   "zero_to_baseline": int((d_ba <= 2).sum())},
            "candidate_centers_with_no_match_within_2px": {"baseline": int((d_ab > 2).sum()),
                                                             "zero_overlap": int((d_ba > 2).sum())},
            "near_tile_boundary_within_edge_radius_px": {"x_axis": x_counts, "y_axis": y_counts},
            "baseline_component_pixel_count": {"min": int(sizes.min()) if len(sizes) else None,
                                                  "median": float(np.median(sizes)) if len(sizes) else None,
                                                  "max": int(sizes.max()) if len(sizes) else None},
            "baseline_peak_to_background": {"min": float(ratios.min()) if len(ratios) else None,
                                              "median": float(np.median(ratios)) if len(ratios) else None,
                                              "p90": float(np.percentile(ratios, 90)) if len(ratios) else None,
                                              "max": float(ratios.max()) if len(ratios) else None},
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "candidate_counts": {
        pol: row["candidate_counts"] for pol, row in results["polarizations"].items()}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
