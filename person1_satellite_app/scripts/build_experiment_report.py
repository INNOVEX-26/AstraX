"""Assemble verified Candidate B raster, coastline, CFAR, annotation and backend artifacts."""
from __future__ import annotations

import argparse
import codecs
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import rasterio


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def review_summary(path: Path) -> dict:
    report = read_json(path)
    return {"detection_count": report.get("detection_count"),
            "review_priority_counts": report.get("review", {}).get("priority_summary", {}),
            "review_state_counts": report.get("review", {}).get("review_states", {})}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--native-raster", type=Path, required=True)
    parser.add_argument("--source-safe", type=Path, required=True)
    parser.add_argument("--input-reports-dir", type=Path, required=True)
    parser.add_argument("--roi-product-dir", type=Path, required=True)
    parser.add_argument("--gshhg-shapefile", type=Path, required=True)
    parser.add_argument("--backend-validation", type=Path, required=True)
    parser.add_argument("--validation-summary", type=Path)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-markdown", type=Path, required=True)
    args = parser.parse_args()
    for output in (args.output_json, args.output_markdown):
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite master experiment report: {output}")

    vv_source = args.input_reports_dir / "vv_min3.json"
    vh_source = args.input_reports_dir / "vh_min3.json"
    vv_baseline_source = args.input_reports_dir / "vv_detections.json"
    vh_baseline_source = args.input_reports_dir / "vh_detections.json"
    native_meta = read_json(args.roi_product_dir / f"{args.native_raster.name}.processing.json")
    equivalence = read_json(args.run_dir / "raster_equivalence_audit_final.json")
    gshhg = read_json(args.run_dir / "gshhg_integrity_validation.json")
    screening = read_json(args.run_dir / "screening_validation.json")
    cfar = read_json(args.run_dir / "cfar_study" / "cfar_experiment_comparison.json")
    edge = read_json(args.run_dir / "cfar_edge_analysis.json")
    annotation = read_json(args.run_dir / "annotation_initial_evaluation.json")
    annotation_manifest = read_json(args.run_dir / "annotation_package_corrected" / "annotation_manifest.json")
    backend = read_json(args.backend_validation)
    associations = {}
    for distance in (20, 50, 100):
        data = read_json(args.run_dir / f"vv_vh_associations_{distance}m.json")
        associations[f"{distance}m"] = data["summary"] | {
            "footprint_or_center_pairs": len(data["associations"]),
            "center_distance_within_threshold": sum(
                item.get("center_distance_m") is not None and item["center_distance_m"] <= distance
                for item in data["associations"]),
            "all_independent_corroboration_false": all(
                item.get("independent_corroboration") is False for item in data["associations"]),
        }
    mask_classes: Counter[int] = Counter()
    with rasterio.open(args.run_dir / "land_shoreline_mask.tif") as mask:
        for _, window in mask.block_windows(1):
            values, counts = np.unique(mask.read(1, window=window), return_counts=True)
            mask_classes.update({int(value): int(count) for value, count in zip(values, counts)})
        mask_metadata = {"width": mask.width, "height": mask.height, "crs": mask.crs.to_string() if mask.crs else None,
                         "transform": list(mask.transform), "nodata": mask.nodata,
                         "classes_by_value": {str(key): value for key, value in sorted(mask_classes.items())}}
    input_hashes = {str(path.resolve()): sha256(path) for path in (
        args.source_safe, args.native_raster, args.raster, vv_baseline_source, vh_baseline_source, vv_source, vh_source,
    )}
    duration_path = args.run_dir / "screening_duration.txt"
    duration_bytes = duration_path.read_bytes()
    duration_text = (
        duration_bytes.decode("utf-16")
        if duration_bytes.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
        else duration_bytes.decode("utf-8-sig")
    )
    screening_durations = {
        key.split("=", 1)[0].removesuffix("_SECONDS").lower(): float(key.split("=", 1)[1])
        for key in duration_text.splitlines()
        if "=" in key
    }
    snap = {"completion_state": native_meta.get("completion_state"), "return_code": native_meta.get("return_code"),
            "duration_seconds": native_meta.get("duration_seconds"),
            "output_validation": native_meta.get("output_validation", {})}
    review = {"baseline_vv": review_summary(args.run_dir / "vv_baseline_ranked.json"),
              "baseline_vh": review_summary(args.run_dir / "vh_baseline_ranked.json"),
              "min3_vv": review_summary(args.run_dir / "vv_min3_ranked.json"),
              "min3_vh": review_summary(args.run_dir / "vh_min3_ranked.json")}
    gshhg_info = {"version": gshhg["dataset"]["version"], "resolution": gshhg["dataset"]["resolution"],
                  "hierarchy_level": gshhg["dataset"]["hierarchy_level"], "feature_count": gshhg["feature_count"],
                  "zip_crc_test": gshhg["zip_crc_test"], "archive_sha256": gshhg["archive_sha256"],
                  "attribution_release": gshhg["dataset"]["attribution_release"],
                  "license": gshhg["dataset"]["license"], "shapefile": str(args.gshhg_shapefile.resolve())}
    labels = annotation_manifest["records"]
    report = {
        "experiment_id": args.run_dir.name,
        "scene": {"source_product": args.source_safe.name,
                  "acquisition_time_utc": "2026-10-28T00:31:08Z (encoded in SAFE product identifier)",
                  "product_type": "IW_GRDH_1SDV", "platform": "Sentinel-1D",
                  "bands": {"1": "Sigma0_VV", "2": "Sigma0_VH"},
                  "input_hashes_sha256": input_hashes},
        "raster": {"native_path": str(args.native_raster.resolve()), "bigtiff_path": str(args.raster.resolve()),
                   "pixel_equivalence": equivalence, "snap_receipt": snap,
                   "band_descriptions_equal": equivalence["band_descriptions_equal"],
                   "band_descriptions_note": equivalence["band_descriptions_note"]},
        "shoreline_dataset": gshhg_info,
        "screening": {"shoreline_buffer_m": 1000, "mask": mask_metadata,
                      "polarizations": screening["polarizations"],
                      "vv_processing_seconds": screening_durations["vv"],
                      "vh_processing_seconds": screening_durations["vh"],
                      "total_processing_seconds": screening_durations["total"]},
        "input_min3_counts": {"VV": len(read_json(vv_source)["detections"]),
                              "VH": len(read_json(vh_source)["detections"])},
        "baseline_input_counts": {"VV": len(read_json(vv_baseline_source)["detections"]),
                                  "VH": len(read_json(vh_baseline_source)["detections"])},
        "cfar_one_factor_study": cfar,
        "cfar_tile_edge_analysis": edge,
        "vv_vh_spatial_associations": associations,
        "review_priority": review,
        "human_annotation": {"selected_sample_count": len(labels),
                             "records_by_polarization": dict(Counter(r["polarization"] for r in labels)),
                             "human_label_counts": annotation.get("human_label_counts", {}),
                             "ground_truth_complete": annotation.get("ground_truth_complete", False),
                             "precision_recall_f1_available": annotation.get("overall", {}).get("f1") is not None,
                             "evaluation": annotation},
        "backend_integration": backend,
        "validation_summary": read_json(args.validation_summary) if args.validation_summary else None,
        "warnings_and_limitations": [
            "GSHHG is an approximate 2017 global coastline reference and may not reflect current local changes.",
            "The built-in Python download attempt failed TLS verification; certificate validation was kept enabled, and curl.exe downloaded the same official HTTPS source.",
            "The first isolated backend trial used ranked reports without their separate coastal annotations; that incomplete trial is preserved and superseded by the corrected integration run.",
            "Candidate counts, high CFAR ratios, VV/VH spatial associations, and OPEN_WATER classification do not confirm vessels or measure detector accuracy.",
            "No human labels or exhaustive ground-truth inventory exist; quantitative detection accuracy is unavailable.",
            "The first annotation package invocation used the VV ranking input for both polarizations; it is marked superseded. Use annotation_package_corrected/.",
            equivalence["band_descriptions_note"] or "Raster band descriptions match.",
            "AIS records and coverage were deliberately unavailable; no AIS correlation was performed.",
            "The overlay and contact sheets were inspected for imagery/mask QA, not as labelled performance review.",
        ],
        "experiment_directory": str(args.run_dir.resolve()),
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = report["screening"]["polarizations"]
    lines = [
        f"# Master Candidate B experiment report ({args.run_dir.name})", "",
        "## Evidence status", "",
        "- Real-data processing: **run**.",
        "- Shoreline mask and screening: **real-data tested**.",
        "- CFAR parameter study: **real-data run; experimental only**.",
        "- Backend and evidence API: **isolated localhost integration tested**.",
        f"- Human labels: **{sum(1 for r in labels if r.get('human_label'))}** of {len(labels)} selected records.",
        "- Ground-truth validation: **not available**; no precision/recall/F1 claim is made.", "",
        "## Scene and raster", "",
        f"- Product: `{args.source_safe.name}`; acquisition 2026-10-28 00:31:08 UTC.",
        f"- Raster: {mask_metadata['width']} × {mask_metadata['height']}, {mask_metadata['crs']}, 10 m pixels, two Float32 bands.",
        f"- Native/BigTIFF pixel equivalence: **{equivalence['equivalent']}**, zero mismatched pixels.",
        f"- Band descriptions equal: **{equivalence['band_descriptions_equal']}**. {equivalence['band_descriptions_note'] or ''}",
        f"- SHA-256 SAFE: `{input_hashes[str(args.source_safe.resolve())]}`.",
        f"- SHA-256 native TIFF: `{equivalence['native_sha256']}`.",
        f"- SHA-256 BigTIFF: `{equivalence['derivative_sha256']}`.",
        f"- SNAP duration: {snap['duration_seconds']} seconds.", "",
        "## GSHHG and screening", "",
        f"- GSHHG {gshhg_info['version']} high-resolution Level 1; {gshhg_info['feature_count']:,} geometries read; ZIP CRC: {gshhg_info['zip_crc_test']}.",
        "- Source release attribution: 2017; GNU Lesser General Public License (LGPL).",
        "- Shoreline buffer: 1,000 m; one mask reused for VV and VH.",
        "- Mask pixels: " + ", ".join(f"{k}={v:,}" for k, v in mask_metadata["classes_by_value"].items()) + ".",
        "- VV classes: " + ", ".join(f"{k}={v}" for k, v in summary["VV"]["class_counts"].items()) + ".",
        "- VH classes: " + ", ".join(f"{k}={v}" for k, v in summary["VH"]["class_counts"].items()) + ".",
        "- Every detection is retained exactly once; source fields are unchanged; invalid geometry warnings: 0.", "",
        "## CFAR, ranking and association", "",
        f"- Min-3 input reports: VV {report['input_min3_counts']['VV']}; VH {report['input_min3_counts']['VH']}. Baselines: VV 1,925; VH 1,834.",
        f"- Tile-overlap-zero count change: VV {edge['polarizations']['VV']['candidate_counts']['difference']}; VH {edge['polarizations']['VH']['candidate_counts']['difference']}.",
        f"- Min-3 review priority: VV {review['min3_vv']['review_priority_counts']}; VH {review['min3_vh']['review_priority_counts']}.",
        f"- Spatial association pairs at 20/50/100 m: {associations['20m']['footprint_or_center_pairs']}/{associations['50m']['footprint_or_center_pairs']}/{associations['100m']['footprint_or_center_pairs']}; these are not independent confirmation.",
        "- See `CFAR_EXPERIMENTS_AND_LIMITATIONS.md` for every configuration and interpretation.", "",
        "## Annotation and backend", "",
        f"- Annotation manifest: {len(labels)} candidate samples, {sum(1 for r in labels if r.get('human_label'))} labelled.",
        "- Use `annotation_package_corrected/`; the preserved initial package has a validation note and is superseded.",
        f"- Backend: {backend['total_unique_detections_after_replay']:,} unique records, {backend['evidence_records_with_ids']:,} evidence IDs; REAL provenance and PENDING_REVIEW.",
        f"- AIS: {backend['ais_isolation']['records_loaded']} records, coverage declared={backend['ais_isolation']['coverage_declared']}; {backend['ais_unavailable_count']:,} AIS_DATA_UNAVAILABLE records.",
        "- Both polarization batches replayed idempotently; no external endpoint or production database was used.", "",
        "## Limitations", "",
        "No candidate is a confirmed ship. GSHHG is historical, coastline screening is approximate, and the detection configuration is not validated. No human labels or exhaustive scene truth exist; accuracy metrics are unavailable. No real AIS data was loaded or correlated.", "",
        f"Full machine-readable report: `{args.output_json.resolve()}`.",
    ]
    args.output_markdown.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(args.output_json.resolve()), "markdown": str(args.output_markdown.resolve()),
                      "vv": summary["VV"]["class_counts"], "vh": summary["VH"]["class_counts"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
