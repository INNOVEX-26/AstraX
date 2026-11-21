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
from .integration import export_batch, send_batch, retry_pending
from .review import review_report, create_review_overlay
from .scene_validation import validate_scene, save_scene_validation_report
from .catalogue import search_scenes, interactive_download
from .roi import inspect_sentinel_scene, plan_roi, run_roi_preprocessing, write_scene_footprint_report
from .polarization import compare_polarization_candidates
from .coastline import prepare_gshhg_dataset, screen_detections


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
    process.add_argument("--target-crs", default=None, help="Projected CRS authority code; defaults to local UTM derived from SAFE scene geolocation")
    process.add_argument("--timeout-seconds", type=int, default=7200)
    process.add_argument("--snap-config", type=Path, help="TOML resource settings; defaults to [tool.astrax.snap] in pyproject.toml")
    process.add_argument("--parallelism", type=int, help="Override SNAP GPT parallelism for this run")
    process.add_argument("--tile-cache", help="Override SNAP GPT tile cache size, for example 256M")
    process.add_argument("--clear-cache", action=argparse.BooleanOptionalAction, default=None,
                         help="Clear SNAP's tile cache after each output row")

    footprint = subparsers.add_parser("scene-footprint", help="Inspect a Sentinel-1 SAFE ZIP and write a footprint/ROI-fit report")
    footprint.add_argument("--input", type=Path, required=True)
    footprint.add_argument("--output-dir", type=Path, default=Path("reports/scene_footprint"))

    roi_process = subparsers.add_parser("roi-process", help="Preprocess one fully-contained 50 km × 50 km Sentinel-1 ROI at 10 m")
    roi_process.add_argument("--input", type=Path, required=True)
    roi_choice = roi_process.add_mutually_exclusive_group(required=True)
    roi_choice.add_argument("--center", nargs=2, type=float, metavar=("LON", "LAT"), help="ROI centre in WGS84 longitude and latitude")
    roi_choice.add_argument("--geojson", type=Path, help="WGS84 GeoJSON Polygon file, exactly 50 km × 50 km in local UTM")
    roi_choice.add_argument("--roi-config", type=Path, help="JSON file with center_lon_lat or geojson_path")
    roi_process.add_argument("--output-dir", type=Path, help="New, separate ROI output directory")
    roi_process.add_argument("--gpt", type=Path, help="Full path to SNAP gpt.exe; optional if gpt is on PATH")
    roi_process.add_argument("--timeout-seconds", type=int, default=7200)
    roi_process.add_argument("--snap-config", type=Path, help="TOML resource settings; defaults to [tool.astrax.snap] in pyproject.toml")
    roi_process.add_argument("--parallelism", type=int, help="Override SNAP GPT parallelism for this run")
    roi_process.add_argument("--tile-cache", help="Override SNAP GPT tile cache size, for example 256M")
    roi_process.add_argument("--clear-cache", action=argparse.BooleanOptionalAction, default=None)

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
    detect.add_argument("--min-peak-to-background", type=float, default=3.0)
    detect.add_argument("--input-scale", choices=["auto", "linear", "db"], default="auto")
    detect.add_argument("--evidence-dir", type=Path, default=Path("outputs/evidence"))

    export = subparsers.add_parser("export-batch", help="Convert detection report to shared API v1 batch JSON")
    export.add_argument("--input", type=Path, required=True)
    export.add_argument("--output", type=Path, default=Path("outputs/integration/detection_batch.json"))
    export.add_argument("--scene-metadata", type=Path, help="Optional JSON metadata overrides")
    export.add_argument("--provenance", choices=["REAL", "SYNTHETIC", "UNKNOWN"], default="UNKNOWN")
    export.add_argument("--evidence-dir", type=Path, default=Path("outputs/review/crops"),
                        help="Directory containing PNG review crops; NPY numerical crops are never uploaded")

    compare_pol = subparsers.add_parser("compare-polarizations", help="Associate VV and VH reports without mutating source candidates")
    compare_pol.add_argument("--vv-report", type=Path, required=True)
    compare_pol.add_argument("--vh-report", type=Path, required=True)
    compare_pol.add_argument("--output", type=Path, default=Path("outputs/polarization/vv_vh_associations.json"))
    compare_pol.add_argument("--association-distance-m", type=float, default=100.0)

    send = subparsers.add_parser("send-batch", help="POST a batch to the local backend; queues locally if unavailable")
    send.add_argument("--input", type=Path, required=True)
    send.add_argument("--backend-url", default=None)
    send.add_argument("--timeout", type=float, default=8.0)
    send.add_argument("--pending-dir", type=Path, default=Path("outputs/pending_batches"))

    review = subparsers.add_parser("review", help="Rank detection candidates for human review using transparent heuristics")
    review.add_argument("--input", type=Path, required=True)
    review.add_argument("--output", type=Path, default=Path("outputs/review/review_report.json"))

    overlay = subparsers.add_parser("overlay", help="Create a detection overlay and evidence PNG crops")
    overlay.add_argument("--raster", type=Path, required=True)
    overlay.add_argument("--detections", type=Path, required=True)
    overlay.add_argument("--output", type=Path, default=Path("outputs/review/detection_overlay.png"))
    overlay.add_argument("--crops-dir", type=Path, default=Path("outputs/review/crops"))
    overlay.add_argument("--max-side", type=int, default=2400)
    overlay.add_argument("--band", type=int, help="Raster band override; defaults to report band, then band 1")

    prepare_coast = subparsers.add_parser("prepare-gshhg", help="Explicitly download and safely extract GSHHG 2.3.7 Level-1 data")
    prepare_coast.add_argument("--data-dir", type=Path, default=Path("data/geospatial/gshhg"))
    prepare_coast.add_argument("--download", action="store_true", help="Download from the official source (never automatic)")

    coastal = subparsers.add_parser("screen-detections", help="Annotate detections with land and coastline screening")
    coastal.add_argument("--raster", type=Path, required=True)
    coastal.add_argument("--detections", type=Path, required=True)
    coastal.add_argument("--shoreline-shp", type=Path, required=True)
    coastal.add_argument("--output", type=Path, required=True)
    coastal.add_argument("--mask-output", type=Path, required=True)
    coastal.add_argument("--shoreline-buffer-m", type=float, default=1000.0)

    scene_check = subparsers.add_parser("validate-scene", help="Audit a processed SAR GeoTIFF and supplied scene/SNAP metadata")
    scene_check.add_argument("--input", type=Path, required=True)
    scene_check.add_argument("--metadata", type=Path, help="Optional operator-verified scene metadata JSON")
    scene_check.add_argument("--report", type=Path, default=Path("reports/scene_validation.json"))
    scene_check.add_argument("--band", type=int, default=1)
    scene_check.add_argument("--sample-size", type=int, default=2048)
    scene_check.add_argument("--value-scale", choices=["auto", "linear", "db"], default="auto")
    scene_check.add_argument("--snap-graph", type=Path, help="Optional SNAP graph XML used for this output")
    scene_check.add_argument("--snap-log", type=Path, help="Optional SNAP GPT execution log")
    scene_check.add_argument("--snap-receipt", type=Path, help="Optional AstraX SNAP completion receipt; auto-detected beside input when omitted")
    scene_check.add_argument("--max-nodata-percent", type=float, default=95.0)


    search_scenes_cmd = subparsers.add_parser("search-scenes", help="Search Copernicus for Sentinel-1 IW GRD products intersecting an AOI")
    search_scenes_cmd.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("WEST", "SOUTH", "EAST", "NORTH"), help="EPSG:4326 bounding box")
    search_scenes_cmd.add_argument("--start", required=True, help="Inclusive start date YYYY-MM-DD")
    search_scenes_cmd.add_argument("--end", required=True, help="Exclusive end date YYYY-MM-DD")
    search_scenes_cmd.add_argument("--product-type", default="IW_GRDH_1S")
    search_scenes_cmd.add_argument("--limit", type=int, default=30)
    search_scenes_cmd.add_argument("--report", type=Path, default=Path("reports/copernicus_scene_search.json"))

    download_scene_cmd = subparsers.add_parser("download-scene", help="Download and verify a Copernicus SAFE ZIP by catalogue UUID")
    download_scene_cmd.add_argument("--product-id", required=True, help="UUID from search-scenes")
    download_scene_cmd.add_argument("--output", type=Path, required=True, help="Destination .zip under data/satellite/raw")

    retry = subparsers.add_parser("retry-pending", help="Retry locally queued batches")
    retry.add_argument("--backend-url", default=None)
    retry.add_argument("--timeout", type=float, default=8.0)
    retry.add_argument("--pending-dir", type=Path, default=Path("outputs/pending_batches"))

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

        if args.command == "scene-footprint":
            scene = inspect_sentinel_scene(args.input)
            files = write_scene_footprint_report(scene, args.output_dir)
            _write_json({"status": "completed", "scene": scene.product_name,
                         "bounds_wgs84": dict(zip(("west", "south", "east", "north"), scene.bounds)),
                         "polarizations": list(scene.polarizations), "report_files": files}, None)
            return 0

        if args.command == "roi-process":
            center, geojson = args.center, args.geojson
            if args.roi_config:
                try:
                    config = json.loads(args.roi_config.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ValueError(f"Unable to read ROI configuration: {exc}") from exc
                if not isinstance(config, dict):
                    raise ValueError("ROI configuration must be a JSON object")
                configured_methods = sum(key in config for key in ("center_lon_lat", "geojson_path", "geojson"))
                if configured_methods != 1:
                    raise ValueError("ROI config must contain exactly one of center_lon_lat, geojson_path, or geojson")
                if "center_lon_lat" in config:
                    center = config["center_lon_lat"]
                elif "geojson_path" in config:
                    geojson = (args.roi_config.parent / config["geojson_path"]).resolve()
                elif "geojson" in config:
                    geojson = config["geojson"]
            output_dir = args.output_dir or Path("outputs/roi_products") / f"{args.input.stem}_ROI_50km"
            result = run_roi_preprocessing(
                args.input, output_dir, center=center, geojson=geojson, gpt_path=args.gpt,
                timeout_seconds=args.timeout_seconds, resource_config_path=args.snap_config,
                parallelism=args.parallelism, tile_cache=args.tile_cache, clear_cache=args.clear_cache,
            )
            _write_json({"status": "completed", **result}, None)
            return 0

        if args.command == "detect":
            cfg = CFARConfig(
                guard_radius=args.guard_radius, training_radius=args.training_radius,
                probability_false_alarm=args.pfa, min_pixels=args.min_pixels,
                max_pixels=args.max_pixels, input_scale=args.input_scale,
                min_peak_to_background=args.min_peak_to_background,
            )
            report = detect_raster(
                args.input, args.output, detector=args.detector, band=args.band,
                tile_size=args.tile_size, overlap=args.overlap, weights=args.weights,
                confidence=args.confidence, cfar_config=cfg, evidence_dir=args.evidence_dir,
            )
            print(json.dumps({"status": report["status"], "detection_count": report["detection_count"],
                             "report_path": str(args.output)}, indent=2))
            return 0

        if args.command == "export-batch":
            report = json.loads(args.input.read_text(encoding="utf-8"))
            metadata = json.loads(args.scene_metadata.read_text(encoding="utf-8")) if args.scene_metadata else None
            batch = export_batch(report, args.output, metadata, args.provenance, args.evidence_dir)
            print(json.dumps({"status": "completed", "batch_id": batch["batch_id"],
                             "detection_count": len(batch["detections"]), "output": str(args.output)}, indent=2))
            return 0

        if args.command == "compare-polarizations":
            vv = json.loads(args.vv_report.read_text(encoding="utf-8"))
            vh = json.loads(args.vh_report.read_text(encoding="utf-8"))
            result = compare_polarization_candidates(
                vv.get("detections", []), vh.get("detections", []), args.association_distance_m,
            )
            result["source_reports"] = {"vv": args.vv_report.name, "vh": args.vh_report.name}
            _write_json(result, args.output)
            return 0

        if args.command == "send-batch":
            result = send_batch(args.input, args.backend_url, args.timeout, args.pending_dir)
            output = {key: value for key, value in result.items() if key != "response"}
            if result.get("response"):
                try:
                    response = json.loads(result["response"])
                    output["backend_response"] = {key: response.get(key) for key in (
                        "batch_id", "scene_id", "scene_data_provenance", "idempotent_replay", "detection_count"
                    )}
                except (TypeError, json.JSONDecodeError):
                    output["backend_response"] = "response received"
            print(json.dumps(output, indent=2))
            return 0 if result["status"] == "sent" else 3

        if args.command == "review":
            result = review_report(args.input, args.output)
            print(json.dumps({"status": "completed", "summary": result["review"]["summary"],
                             "output": str(args.output)}, indent=2))
            return 0

        if args.command == "overlay":
            result = create_review_overlay(args.raster, args.detections, args.output, args.crops_dir, args.max_side, args.band)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "prepare-gshhg":
            result = prepare_gshhg_dataset(args.data_dir, download=args.download)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "screen-detections":
            result = screen_detections(args.raster, args.detections, args.shoreline_shp,
                                       args.output, args.mask_output, args.shoreline_buffer_m)
            print(json.dumps({"status": "completed", "output": str(args.output),
                              "mask": str(args.mask_output), "summary": result["coastal_screening"]["summary"]}, indent=2))
            return 0

        if args.command == "validate-scene":
            report = validate_scene(
                args.input,
                args.metadata,
                band=args.band,
                sample_size=args.sample_size,
                value_scale=args.value_scale,
                snap_graph_path=args.snap_graph,
                snap_log_path=args.snap_log,
                snap_receipt_path=args.snap_receipt,
                max_nodata_percent=args.max_nodata_percent,
            )
            save_scene_validation_report(report, args.report)
            print(json.dumps({
                "status": report["status"],
                "readiness": report["readiness"],
                "report": str(args.report.resolve()),
                "warning_count": len(report["warnings"]),
                "error_count": len(report["errors"]),
            }, indent=2))
            return 0 if report["status"] != "FAILED" else 2


        if args.command == "search-scenes":
            result = search_scenes(args.bbox, args.start, args.end, product_type=args.product_type, limit=args.limit)
            _write_json(result, args.report)
            return 0

        if args.command == "download-scene":
            result = interactive_download(args.product_id, args.output)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "retry-pending":
            result = retry_pending(args.backend_url, args.pending_dir, args.timeout)
            print(json.dumps(result, indent=2))
            return 0

        if args.command == "snap-process":
            polarizations = tuple(part.strip().upper() for part in args.polarizations.split(",") if part.strip())
            result = run_snap_preprocessing(
                args.input, args.output, gpt_path=args.gpt, polarizations=polarizations,
                resolution_m=args.resolution_m, target_crs=args.target_crs,
                timeout_seconds=args.timeout_seconds,
                resource_config_path=args.snap_config,
                parallelism=args.parallelism, tile_cache=args.tile_cache, clear_cache=args.clear_cache,
            )
            _write_json({
                "status": "completed", "input_path": result.input_path,
                "output_path": result.output_path, "graph_path": result.graph_path,
                "return_code": result.return_code, "completion_state": result.completion_state,
                "duration_seconds": result.duration_seconds, "resource_config": result.resource_config,
                "log_path": result.log_path, "receipt_path": result.receipt_path,
            }, None)
            return 0
    except (FileNotFoundError, NotADirectoryError, ValueError, RuntimeError, TimeoutError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
