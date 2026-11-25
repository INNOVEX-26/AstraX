"""Generate and optionally load a deterministic SYNTHETIC GarudaNetra demo dataset.

This utility does not download data or pretend to produce Sentinel-1 observations.
It creates SAR-style illustrative PNG previews/evidence and sends explicitly
SYNTHETIC candidate records through the application's existing public API.

Run from the backend directory:
    python scripts/seed_synthetic_demo.py
    python scripts/seed_synthetic_demo.py --base-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import json
import math
import random
import struct
import zlib
from pathlib import Path
from typing import Any

import httpx

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = BACKEND_ROOT / "data"
OUTPUT_ROOT = DATA_ROOT / "generated_demo"
PROVENANCE = "SYNTHETIC"
GENERATOR_VERSION = "garudanetra-synthetic-demo-v1"

SCENES: list[dict[str, Any]] = [
    {
        "scene_id": "GN-SYNTH-CHENNAI-20261122-A",
        "acquisition_time_utc": "2026-11-22T04:30:00Z",
        "region_label": "Chennai offshore demonstration sector",
        "footprint_bbox": {
            "min_longitude": 80.05, "min_latitude": 12.95,
            "max_longitude": 80.78, "max_latitude": 13.34,
        },
        "detections": [
            {"detection_id": "GN-DEMO-001", "latitude": 13.0500, "longitude": 80.3100,
             "confidence": 0.91, "bbox_pixels": [120, 180, 151, 190], "estimated_length_m": 118,
             "polarization": "VV", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 5100, "geolocation_quality": "GOOD"},
            {"detection_id": "GN-DEMO-002", "latitude": 13.1000, "longitude": 80.4200,
             "confidence": 0.78, "bbox_pixels": [220, 110, 247, 120], "estimated_length_m": 92,
             "polarization": "VH", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 8200, "geolocation_quality": "MODERATE"},
            {"detection_id": "GN-DEMO-003", "latitude": 13.2400, "longitude": 80.6500,
             "confidence": 0.84, "bbox_pixels": [320, 290, 350, 300], "estimated_length_m": 105,
             "polarization": "VV", "coastal_classification": "SHORELINE_ZONE",
             "shoreline_distance_m": 1450, "geolocation_quality": "GOOD"},
        ],
    },
    {
        "scene_id": "GN-SYNTH-CHENNAI-20261122-B",
        "acquisition_time_utc": "2026-11-22T05:00:00Z",
        "region_label": "South-east Chennai demonstration sector",
        "footprint_bbox": {
            "min_longitude": 80.12, "min_latitude": 13.02,
            "max_longitude": 80.90, "max_latitude": 13.48,
        },
        "detections": [
            {"detection_id": "GN-DEMO-004", "latitude": 13.1800, "longitude": 80.4600,
             "confidence": 0.94, "bbox_pixels": [140, 120, 174, 130], "estimated_length_m": 132,
             "polarization": "VH", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 10400, "geolocation_quality": "GOOD"},
            {"detection_id": "GN-DEMO-005", "latitude": 13.2700, "longitude": 80.8200,
             "confidence": 0.73, "bbox_pixels": [260, 240, 290, 249], "estimated_length_m": 101,
             "polarization": "VV", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 6900, "geolocation_quality": "MODERATE"},
            {"detection_id": "GN-DEMO-006", "latitude": 13.3000, "longitude": 80.3000,
             "confidence": 0.88, "bbox_pixels": [360, 160, 386, 169], "estimated_length_m": 96,
             "polarization": "VV", "coastal_classification": "SHORELINE_ZONE",
             "shoreline_distance_m": 2100, "geolocation_quality": "GOOD"},
        ],
    },
    {
        "scene_id": "GN-SYNTH-BAY-20261123-C",
        "acquisition_time_utc": "2026-11-23T06:15:00Z",
        "region_label": "Northern Bay demonstration sector",
        "footprint_bbox": {
            "min_longitude": 80.02, "min_latitude": 13.10,
            "max_longitude": 81.02, "max_latitude": 13.78,
        },
        "detections": [
            {"detection_id": "GN-DEMO-007", "latitude": 13.7200, "longitude": 80.9500,
             "confidence": 0.81, "bbox_pixels": [160, 300, 190, 309], "estimated_length_m": 110,
             "polarization": "VH", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 15800, "geolocation_quality": "MODERATE"},
            {"detection_id": "GN-DEMO-008", "latitude": 13.4200, "longitude": 80.1600,
             "confidence": 0.68, "bbox_pixels": [290, 100, 316, 109], "estimated_length_m": 88,
             "polarization": "VV", "coastal_classification": "SHORELINE_ZONE",
             "shoreline_distance_m": 720, "geolocation_quality": "UNKNOWN"},
            {"detection_id": "GN-DEMO-009", "latitude": 13.3200, "longitude": 80.5100,
             "confidence": 0.96, "bbox_pixels": [100, 200, 132, 210], "estimated_length_m": 126,
             "polarization": "VH", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 9200, "geolocation_quality": "GOOD"},
            {"detection_id": "GN-DEMO-010", "latitude": 13.5200, "longitude": 80.8800,
             "confidence": 0.76, "bbox_pixels": [380, 260, 408, 270], "estimated_length_m": 99,
             "polarization": "VV", "coastal_classification": "OPEN_WATER",
             "shoreline_distance_m": 13100, "geolocation_quality": "MODERATE"},
        ],
    },
]


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    body = tag + payload
    return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def _write_png(path: Path, width: int, height: int, rows: list[bytes]) -> None:
    raw = b"".join(b"\x00" + row for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    encoded = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=8))
        + _png_chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded)


def _pixel_for(x: int, y: int, rng: random.Random, cx: float, cy: float,
               length: float, thickness: float, angle: float) -> tuple[int, int, int]:
    # Dark-water speckle field with a synthetic elongated high-return target.
    base = 8 + int(rng.random() * 25) + int(4 * math.sin(y / 9.0))
    dx, dy = x - cx, y - cy
    u = dx * math.cos(angle) + dy * math.sin(angle)
    v = -dx * math.sin(angle) + dy * math.cos(angle)
    if abs(u) <= length / 2 and abs(v) <= thickness / 2:
        value = min(250, 168 + int(rng.random() * 78))
        return value, min(255, value + 2), min(255, value + 6)
    return base // 2, int(base * 0.78), min(255, base + 7)


def _render_png(path: Path, width: int, height: int, seed: int,
                box: tuple[int, int, int, int] | None = None) -> None:
    rng = random.Random(seed)
    if box:
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        length, thickness = max(18, (x1 - x0) * 2.1), max(5, (y1 - y0) * 1.8)
    else:
        cx, cy = width * 0.51, height * 0.48
        length, thickness = width * 0.09, max(4, height * 0.018)
    angle = rng.uniform(-0.25, 0.25)
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            row.extend(_pixel_for(x, y, rng, cx, cy, length, thickness, angle))
        rows.append(bytes(row))

    # Draw a thin amber review box and center crosshair over the simulated return.
    x0 = max(2, int(cx - length / 2 - 5))
    x1 = min(width - 3, int(cx + length / 2 + 5))
    y0 = max(2, int(cy - thickness / 2 - 5))
    y1 = min(height - 3, int(cy + thickness / 2 + 5))
    amber = (255, 170, 42)
    mutable = [bytearray(row) for row in rows]

    def put(x: int, y: int, colour: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            offset = x * 3
            mutable[y][offset:offset + 3] = bytes(colour)

    for x in range(x0, x1 + 1):
        put(x, y0, amber)
        put(x, y1, amber)
    for y in range(y0, y1 + 1):
        put(x0, y, amber)
        put(x1, y, amber)
    for delta in range(-7, 8):
        put(int(cx) + delta, int(cy), (80, 210, 255))
        put(int(cx), int(cy) + delta, (80, 210, 255))
    _write_png(path, width, height, [bytes(row) for row in mutable])



def _render_scene_preview(path: Path, width: int, height: int, seed: int,
                          candidates: list[dict[str, Any]]) -> None:
    """Draw an illustrative scene panel with one marked return per fixture candidate."""
    rng = random.Random(seed)
    lats = [float(item["latitude"]) for item in candidates]
    lons = [float(item["longitude"]) for item in candidates]
    lat_min, lat_max = min(lats) - 0.05, max(lats) + 0.05
    lon_min, lon_max = min(lons) - 0.05, max(lons) + 0.05
    targets = []
    for item in candidates:
        x = int(28 + (float(item["longitude"]) - lon_min) / max(1e-9, lon_max - lon_min) * (width - 56))
        y = int(28 + (lat_max - float(item["latitude"])) / max(1e-9, lat_max - lat_min) * (height - 56))
        length = max(18, min(38, int(float(item.get("estimated_length_m") or 100) / 4)))
        targets.append((x, y, length, str(item["detection_id"])))

    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            grain = 7 + int(rng.random() * 24) + int(3 * math.sin(y / 8.0))
            nearest = None
            for tx, ty, length, _label in targets:
                if abs(x - tx) <= length / 2 and abs(y - ty) <= 3:
                    nearest = 178 + int(rng.random() * 65)
                    break
            if nearest is None:
                row.extend((grain // 2, int(grain * 0.78), min(255, grain + 8)))
            else:
                row.extend((nearest, min(255, nearest + 2), min(255, nearest + 8)))
        rows.append(bytearray(row))

    def put(x: int, y: int, colour: tuple[int, int, int]) -> None:
        if 0 <= x < width and 0 <= y < height:
            offset = x * 3
            rows[y][offset:offset + 3] = bytes(colour)

    for tx, ty, length, _label in targets:
        x0, x1 = max(2, tx - length // 2 - 5), min(width - 3, tx + length // 2 + 5)
        y0, y1 = max(2, ty - 8), min(height - 3, ty + 8)
        for x in range(x0, x1 + 1):
            put(x, y0, (255, 170, 42)); put(x, y1, (255, 170, 42))
        for y in range(y0, y1 + 1):
            put(x0, y, (255, 170, 42)); put(x1, y, (255, 170, 42))
        for delta in range(-5, 6):
            put(tx + delta, ty, (80, 210, 255)); put(tx, ty + delta, (80, 210, 255))
    _write_png(path, width, height, [bytes(row) for row in rows])

def generate_assets(output_root: Path = OUTPUT_ROOT) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    preview_root = output_root / "previews"
    evidence_root = output_root / "evidence"
    batch_root = output_root / "batches"
    preview_root.mkdir(parents=True, exist_ok=True)
    evidence_root.mkdir(parents=True, exist_ok=True)
    batch_root.mkdir(parents=True, exist_ok=True)

    catalog: list[dict[str, Any]] = []
    for scene_index, scene in enumerate(SCENES, start=1):
        scene_detections = scene["detections"]
        scene_key = scene["scene_id"]
        preview_path = preview_root / f"{scene_key}.png"
        # The overview is an illustrative scene tile with candidate boxes, not a source raster.
        _render_scene_preview(preview_path, 512, 512, seed=20261124 + scene_index, candidates=scene_detections)
        evidence_files = []
        for candidate_index, candidate in enumerate(scene_detections, start=1):
            evidence_path = evidence_root / f"{candidate['detection_id']}.png"
            _render_png(
                evidence_path, 320, 220,
                seed=20261124 + scene_index * 100 + candidate_index,
            )
            evidence_files.append({
                "detection_id": candidate["detection_id"],
                "path": str(evidence_path.relative_to(output_root)).replace("\\", "/"),
                "sha256_note": "Computed by the backend evidence endpoint on upload",
            })
        catalog.append({
            "scene_id": scene_key,
            "region_label": scene["region_label"],
            "acquisition_time_utc": scene["acquisition_time_utc"],
            "data_provenance": PROVENANCE,
            "platform": "SYNTHETIC_SIMULATOR",
            "product_type": "SYNTHETIC_SAR_STYLE",
            "candidate_count": len(scene_detections),
            "preview_path": str(preview_path.relative_to(output_root)).replace("\\", "/"),
            "evidence": evidence_files,
        })

    manifest = {
        "manifest_version": 1,
        "generator": GENERATOR_VERSION,
        "data_provenance": PROVENANCE,
        "generated_assets_are_real_satellite_data": False,
        "generated_assets_are_real_vessel_observations": False,
        "scene_count": len(SCENES),
        "candidate_count": sum(len(s["detections"]) for s in SCENES),
        "ais_csv": "backend/data/demo_ais.csv",
        "ais_coverage_json": "backend/data/demo_ais_coverage.json",
        "scenes": catalog,
        "limitations": [
            "All scene previews, evidence chips, candidate positions and detector-strength values are generated fixtures.",
            "The scene previews are PNG illustrations; they are not Sentinel-1 source rasters or calibrated SAR measurements.",
            "The AIS CSV is generated fixture data and does not represent actual vessel traffic or radio coverage.",
            "The review-priority score is computed by the backend heuristic and is not a probability or finding of illegal activity.",
        ],
    }
    (output_root / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    (output_root / "candidate_fixtures.json").write_text(
        json.dumps(SCENES, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def _build_batch(scene: dict[str, Any], evidence_ids: dict[str, str]) -> dict[str, Any]:
    bbox = scene["footprint_bbox"]
    detections = []
    for candidate in scene["detections"]:
        detections.append({
            "detection_id": candidate["detection_id"],
            "source_detection_id": candidate["detection_id"].replace("GN-DEMO-", "TARGET-"),
            "latitude": candidate["latitude"],
            "longitude": candidate["longitude"],
            "confidence": candidate["confidence"],
            "bbox_pixels": candidate["bbox_pixels"],
            "estimated_length_m": candidate["estimated_length_m"],
            "repeat_count": 1,
            "geolocation_quality": candidate["geolocation_quality"],
            "evidence_id": evidence_ids[candidate["detection_id"]],
            "polarization": candidate["polarization"],
            "coastal_classification": candidate["coastal_classification"],
            "shoreline_distance_m": candidate["shoreline_distance_m"],
        })
    return {
        "schema_version": "1.0",
        "batch_id": f"GN-SYNTH-BATCH-{scene['scene_id']}",
        "scene": {
            "scene_id": scene["scene_id"],
            "platform": "SYNTHETIC_SIMULATOR",
            "product_type": "SYNTHETIC_SAR_STYLE",
            "acquisition_time_utc": scene["acquisition_time_utc"],
            "data_provenance": PROVENANCE,
            "crs": "EPSG:4326",
            "footprint_bbox": bbox,
        },
        "detector": {
            "name": "SYNTHETIC_FIXTURE",
            "version": GENERATOR_VERSION,
            "model_name": None,
        },
        "detections": detections,
    }


def seed_api(base_url: str, output_root: Path, timeout: float = 20.0) -> dict[str, Any]:
    base_url = base_url.rstrip("/")
    results = []
    with httpx.Client(timeout=timeout) as client:
        health = client.get(f"{base_url}/api/v1/health")
        health.raise_for_status()
        ais_response = client.get(f"{base_url}/api/v1/ais/status")
        ais_response.raise_for_status()
        ais = ais_response.json()
        if ais.get("data_provenance") != PROVENANCE or ais.get("ais_records_loaded", 0) < 8:
            raise RuntimeError(
                "The backend did not load the expanded synthetic AIS fixtures. "
                "Check AIS_CSV_PATH=data/demo_ais.csv and "
                "AIS_COVERAGE_PATH=data/demo_ais_coverage.json, then restart the backend."
            )

        evidence_ids: dict[str, str] = {}
        for scene in SCENES:
            for candidate in scene["detections"]:
                detection_id = candidate["detection_id"]
                image_path = output_root / "evidence" / f"{detection_id}.png"
                with image_path.open("rb") as image_stream:
                    response = client.post(
                        f"{base_url}/api/v1/evidence",
                        data={
                            "detection_id": detection_id,
                            "source_scene_id": scene["scene_id"],
                            "data_provenance": PROVENANCE,
                        },
                        files={"file": (image_path.name, image_stream, "image/png")},
                    )
                response.raise_for_status()
                evidence_ids[detection_id] = response.json()["evidence_id"]

        for scene in SCENES:
            batch = _build_batch(scene, evidence_ids)
            response = client.post(f"{base_url}/api/v1/detections/bulk", json=batch)
            response.raise_for_status()
            result = response.json()
            if result.get("detection_count") != len(scene["detections"]):
                raise RuntimeError(f"Unexpected ingest count for {scene['scene_id']}")
            batch_file = output_root / "batches" / f"{scene['scene_id']}.json"
            batch_file.write_text(json.dumps(batch, indent=2) + "\n", encoding="utf-8")
            results.append({
                "scene_id": scene["scene_id"],
                "batch_id": result["batch_id"],
                "detection_count": result["detection_count"],
                "idempotent_replay": result.get("idempotent_replay", False),
            })

        summary_response = client.get(f"{base_url}/api/v1/metrics/summary")
        summary_response.raise_for_status()
        summary = summary_response.json()

    report = {
        "status": "SEEDED",
        "base_url": base_url,
        "data_provenance": PROVENANCE,
        "scene_batches": results,
        "seeded_candidate_count": sum(item["detection_count"] for item in results),
        "backend_summary_after_seed": summary,
        "note": "The backend computes AIS matching and review-priority scores. All input candidates/evidence/AIS rows remain synthetic.",
    }
    (output_root / "seed_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        help="Optional running backend URL. When supplied, upload the generated evidence and ingest all demo batches.",
    )
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()

    output_root = args.output_dir.expanduser().resolve()
    manifest = generate_assets(output_root)
    print(f"Generated {manifest['scene_count']} synthetic scene previews and {manifest['candidate_count']} evidence fixtures.")
    print(f"Asset manifest: {output_root / 'manifest.json'}")
    print(f"Provenance: {PROVENANCE} — not real Sentinel-1 or AIS data.")

    if not args.base_url:
        print("To load these records into the running API, rerun with --base-url http://127.0.0.1:8000")
        return 0

    report = seed_api(args.base_url, output_root, timeout=args.timeout)
    print(f"Seeded {report['seeded_candidate_count']} synthetic candidates across {len(report['scene_batches'])} scene batches.")
    print(f"Seed report: {output_root / 'seed_report.json'}")
    print("Refresh the dashboard in LIVE mode to view the generated data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
