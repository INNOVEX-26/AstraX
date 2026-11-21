"""Controlled one-factor CFAR study for both Candidate B polarizations."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio

from person1_app.cfar import CFARConfig
from person1_app.detection import detect_raster


BASELINE = CFARConfig(guard_radius=2, training_radius=8, probability_false_alarm=1e-5,
                      min_pixels=1, max_pixels=5000, input_scale="linear", min_peak_to_background=3)
STUDIES = [
    ("pixel_min5", {"min_pixels": 5}),
    ("pixel_min8", {"min_pixels": 8}),
    ("pfa_1e4", {"probability_false_alarm": 1e-4}),
    ("pfa_1e6", {"probability_false_alarm": 1e-6}),
    ("guard3_train12", {"guard_radius": 3, "training_radius": 12}),
    ("guard4_train16", {"guard_radius": 4, "training_radius": 16}),
    ("min_ratio_2p5", {"min_peak_to_background": 2.5}),
    ("min_ratio_4", {"min_peak_to_background": 4.0}),
    ("max_component100", {"max_pixels": 100}),
    ("overlap0", {"overlap": 0}),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def summarize(report: dict, duration: float, input_hash: str, configuration: dict,
              band: int, tile_size: int, overlap: int, warning_list: list[str]) -> dict:
    detections = report["detections"]
    sizes = [int((d.get("detector_details") or {}).get("pixel_count", 0)) for d in detections]
    ratios = [float((d.get("detector_details") or {}).get("peak_to_background", 0)) for d in detections]
    peaks = [float((d.get("detector_details") or {}).get("peak_intensity", 0)) for d in detections]
    backgrounds = [float((d.get("detector_details") or {}).get("background_mean", 0)) for d in detections]

    def stats(values):
        if not values:
            return {"count": 0}
        return {"count": len(values), "min": float(np.min(values)), "p25": float(np.percentile(values, 25)),
                "median": float(np.median(values)), "p75": float(np.percentile(values, 75)),
                "p90": float(np.percentile(values, 90)), "max": float(np.max(values))}

    return {"input_sha256": input_hash, "band": band, "polarization": "VV" if band == 1 else "VH",
            "configuration": configuration, "tile_size": tile_size, "tile_overlap": overlap,
            "candidate_count": len(detections), "component_size_distribution": dict(sorted(Counter(sizes).items())),
            "component_size_stats_pixels": stats(sizes), "peak_to_background_stats": stats(ratios),
            "peak_intensity_stats": stats(peaks), "background_mean_stats": stats(backgrounds),
            "runtime_seconds": duration, "warnings": warning_list, "output_report": report["output_path"]}


def run(raster_path: Path, out_dir: Path, tile_size: int = 1024, overlap: int = 128) -> dict:
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite a non-empty experiment directory: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    input_hash = sha256(raster_path)
    with rasterio.open(raster_path) as ds:
        valid_fraction = {}
        for band in (1, 2):
            valid_count = 0
            for _, window in ds.block_windows(band):
                valid_count += int(np.count_nonzero(ds.read_masks(band, window=window)))
            valid_fraction[str(band)] = {"valid_pixels": valid_count, "total_pixels": ds.width * ds.height,
                                         "nodata_pixels": ds.width * ds.height - valid_count}
    configurations = [{"name": "baseline_reference", "config": BASELINE, "tile_size": tile_size, "overlap": overlap},
                      {"name": "min3_reference", "config": CFARConfig(**{**BASELINE.__dict__, "min_pixels": 3}),
                       "tile_size": tile_size, "overlap": overlap}]
    for name, updates in STUDIES:
        kwargs = {**BASELINE.__dict__, **{k: v for k, v in updates.items() if k != "overlap"}}
        configurations.append({"name": name, "config": CFARConfig(**kwargs), "tile_size": tile_size,
                               "overlap": updates.get("overlap", overlap)})
    output_rows = []
    for band in (1, 2):
        for item in configurations:
            cfg: CFARConfig = item["config"]
            output = out_dir / f"{item['name']}_{'vv' if band == 1 else 'vh'}.json"
            captured = []
            started = time.perf_counter()
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                report = detect_raster(raster_path, output, band=band, tile_size=item["tile_size"],
                                       overlap=item["overlap"], cfar_config=cfg)
            duration = time.perf_counter() - started
            captured = [f"{w.category.__name__}: {w.message}" for w in caught]
            report["output_path"] = str(output.resolve())
            report["warnings"] = captured
            # Ensure the generated report itself records the exact settings used.
            report["cfar_config"] = cfg.__dict__
            output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            row = summarize(report, duration, input_hash, cfg.__dict__, band,
                            item["tile_size"], item["overlap"], captured)
            output_rows.append({"name": item["name"], **row})
            print(f"{item['name']} band={band} candidates={len(report['detections'])} runtime={duration:.2f}s", flush=True)
    result = {"method": "one-factor-at-a-time; outputs remain experimental",
              "input_raster": str(raster_path.resolve()), "input_sha256": input_hash,
              "raster_dimensions": None,
              "nodata_and_valid_pixel_counts": valid_fraction,
              "baseline_configuration": BASELINE.__dict__, "tile_size_default": tile_size,
              "tile_overlap_default": overlap, "experiments": output_rows,
              "caveat": "Candidate-count reduction is not evidence of higher precision. No vessel ground truth is available."}
    with rasterio.open(raster_path) as ds:
        result["raster_dimensions"] = [ds.width, ds.height]
        result["crs"] = ds.crs.to_string() if ds.crs else None
    (out_dir / "cfar_experiment_comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tile-size", type=int, default=1024)
    parser.add_argument("--overlap", type=int, default=128)
    args = parser.parse_args()
    run(args.raster, args.output_dir, args.tile_size, args.overlap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
