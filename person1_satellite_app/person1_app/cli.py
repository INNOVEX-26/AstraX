from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ingest import inspect_satellite_input, scan_satellite_inputs
from .raster import create_preview, inspect_raster, save_raster_report
from .snap import run_snap_preprocessing
from .detection import detect_raster
from .cfar import CFARConfig


def _write_json(data: dict, path: Path | None) -> None:
    rendered = json.dumps(data, indent=2)
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered + "\n", encoding="utf-8")
        print(f"Report saved: {path}")
    print(rendered)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="person1-satellite",
        description="Person 1 satellite ingestion and Sentinel-1 preprocessing tools",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="Find SAFE products, ZIP archives and GeoTIFFs")
    scan.add_argument("--input-dir", type=Path, default=Path("data/satellite/raw"))
    scan.add_argument("--report", type=Path, default=Path("reports/satellite_inventory.json"))

    identify = subparsers.add_parser("identify", help="Validate one SAFE, ZIP or GeoTIFF input")
    identify.add_argument("--input", type=Path, required=True)
    identify.add_argument("--report", type=Path)

    inspect = subparsers.add_parser("inspect", help="Inspect GeoTIFF metadata and sampled statistics")
    inspect.add_argument("--input", type=Path, required=True)
    inspect.add_argument("--report", type=Path, default=Path("reports/raster_inspection.json"))
    inspect.add_argument("--sample-size", type=int, default=1024)

    preview = subparsers.add_parser("preview", help="Create a stretched grayscale PNG preview")
    preview.add_argument("--input", type=Path, required=True)
    preview.add_argument("--output", type=Path, default=Path("outputs/previews/satellite_preview.png"))
    preview.add_argument("--band", type=int, default=1)
    preview.add_argument("--max-side", type=int, default=1800)

    process = subparsers.add_parser("snap-process", help="Preprocess Sentinel-1 GRD using ESA SNAP GPT")
    process.add_argument("--input", type=Path, required=True)
    process.add_argument("--output", type=Path, default=Path("data/satellite/processed/sentinel1_sigma0.tif"))
    process.add_argument("--gpt", type=Path, help="Full path to SNAP gpt.exe; optional if gpt is on PATH")
    process.add_argument("--polarizations", default="VV,VH", help="Comma-separated list: VV,VH or another available polarization")
    process.add_argument("--resolution-m", type=float, default=20.0)
    process.add_argument("--target-crs", default="EPSG:32644", help="Default EPSG:32644 is UTM 44N for the Chennai area")
    process.add_argument("--timeout-seconds", type=int, default=7200)

    detect = subparsers.add_parser("detect", help="Run ship detection on a processed raster")
    detect.add_argument("--input", type=Path, required=True)
    detect.add_argument("--output", type=Path, default=Path("outputs/detections/detections.json"))
    detect.add_argument("--detector", choices=["cfar", "yolo"], default="cfar")
    detect.add_argument("--band", type=int, default=1)
    detect.add_argument("--tile-size", type=int, default=1024)
    detect.add_argument("--overlap", type=int, default=128)
    detect.add_argument("--weights", type=Path)
    detect.add_argument("--confidence", type=float, default=0.25)
    detect.add_argument("--guard-radius", type=int, default=2)
    detect.add_argument("--training-radius", type=int, default=8)
    detect.add_argument("--pfa", type=float, default=1e-5)
    detect.add_argument("--min-pixels", type=int, default=1)
    detect.add_argument("--max-pixels", type=int, default=5000)
    detect.add_argument("--input-scale", choices=["auto", "linear", "db"], default="auto")
    detect.add_argument("--evidence-dir", type=Path, default=Path("outputs/evidence"))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            items = [item.to_dict() for item in scan_satellite_inputs(args.input_dir)]
            report = {"input_directory": str(args.input_dir.resolve()), "count": len(items), "items": items}
            _write_json(report, args.report)
            return 0

        if args.command == "identify":
            info = inspect_satellite_input(args.input).to_dict()
            _write_json(info, args.report)
            return 0 if info["valid"] else 2

        if args.command == "inspect":
            report = inspect_raster(args.input, args.sample_size)
            output = save_raster_report(report, args.report)
            _write_json(report, None)
            print(f"Report saved: {output}")
            return 0

        if args.command == "preview":
            result = create_preview(args.input, args.output, args.band, args.max_side)
            _write_json(result, None)
            return 0

        if args.command == "detect":
            cfg = CFARConfig(
                guard_radius=args.guard_radius, training_radius=args.training_radius,
                probability_false_alarm=args.pfa, min_pixels=args.min_pixels,
                max_pixels=args.max_pixels, input_scale=args.input_scale,
            )
            report = detect_raster(
                args.input, args.output, detector=args.detector, band=args.band,
                tile_size=args.tile_size, overlap=args.overlap, weights=args.weights,
                confidence=args.confidence, cfar_config=cfg, evidence_dir=args.evidence_dir,
            )
            print(json.dumps({"status": report["status"], "detection_count": report["detection_count"],
                             "report_path": str(args.output)}, indent=2))
            return 0

        if args.command == "snap-process":
            polarizations = tuple(part.strip().upper() for part in args.polarizations.split(",") if part.strip())
            result = run_snap_preprocessing(
                args.input, args.output, gpt_path=args.gpt, polarizations=polarizations,
                resolution_m=args.resolution_m, target_crs=args.target_crs,
                timeout_seconds=args.timeout_seconds,
            )
            _write_json({
                "status": "completed", "input_path": result.input_path,
                "output_path": result.output_path, "graph_path": result.graph_path,
                "return_code": result.return_code, "log_path": result.log_path,
            }, None)
            return 0
    except (FileNotFoundError, NotADirectoryError, ValueError, RuntimeError, TimeoutError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
