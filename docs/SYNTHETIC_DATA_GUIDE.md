# Generated synthetic dataset guide

This repository now includes repeatable generated fixtures for the integrated dashboard and the Person 1 raster workflow. Every generated file is marked or documented as SYNTHETIC. The packs make the software easier to run and demonstrate; they do not fill the gap for genuine satellite acquisitions, independently sourced labels, or verified model weights.

## 1. Integrated LIVE dashboard pack

From the backend directory, with the API running:

    python scripts/seed_synthetic_demo.py --base-url http://127.0.0.1:8000

The script creates its files under backend/data/generated_demo/:

| Asset | Contents |
| --- | --- |
| manifest.json | Generator version, scene inventory, candidate count and data limitations |
| candidate_fixtures.json | Three scene batches and ten generated candidate fixtures |
| previews/*.png | Illustrative scene thumbnails with a location for each generated candidate |
| evidence/*.png | Ten candidate evidence preview images uploaded through the evidence API |
| batches/*.json | Exact API batch payloads used for each scene |
| seed_report.json | API ingest response summary and provenance |

The API stores the ten generated candidate records in the configured database and the PNG evidence under the configured evidence directory. The fixed batch IDs and evidence hash deduplication make retries safe for the same database. Use a fresh database when you need a clean demonstration reset.

The provided backend/.env.example selects backend/data/demo_ais.csv and backend/data/demo_ais_coverage.json. Without an environment file, the backend retains its original smaller sample AIS fixture for backward compatibility and tests. They contain eight synthetic AIS observations and a declared synthetic fixture envelope. Do not use that envelope as evidence of real AIS radio coverage. The generated records are designed to exercise AIS Matched, Unmatched Candidate, and AIS Data Unavailable. The backend, not the client, computes the match result and review-priority heuristic.

Before seeding, verify that backend/.env does not override AIS_CSV_PATH or AIS_COVERAGE_PATH with an older dataset path. Restart the backend after changing either variable.

## 2. Person 1 SAR-style raster pack

From person1_satellite_app/:

    python -m pip install -e ".[test]"
    python scripts/create_synthetic_training_pack.py --output-dir data/synthetic_demo_pack

The default generator creates six 512 by 512 scenes. Files are written beneath data/synthetic_demo_pack/:

| Asset | Contents |
| --- | --- |
| rasters/*.tif | Two-band Float32 GeoTIFF with artificial VV-style and VH-style channels |
| previews/*.png | Grayscale preview with labelled candidate boxes |
| images/train, images/val, images/test | Preview images assigned to software-test splits |
| annotations/voc/*.xml | Pascal VOC annotation files |
| annotations/coco/instances.json | COCO image and bounding-box annotation document |
| labels/*.txt and labels/train, labels/val, labels/test | YOLO-format labels |
| scene_index.json and scene_index.csv | Scene metadata and target coordinates |
| dataset.yaml | Minimal YOLO dataset configuration |
| manifest.json | Provenance, counts, output inventory and limitations |

For a smoke test, from person1_satellite_app/:

    python -m person1_app.cli inspect --input data/synthetic_demo_pack/rasters/GN-SYNTH-SCENE-001.tif
    python -m person1_app.cli preview --input data/synthetic_demo_pack/rasters/GN-SYNTH-SCENE-001.tif --band 1 --output outputs/previews/synthetic-scene-001.png
    python -m person1_app.cli detect --input data/synthetic_demo_pack/rasters/GN-SYNTH-SCENE-001.tif --band 1 --output outputs/detections/synthetic-scene-001.json

Detection counts can vary with CFAR parameters. They are not an accuracy score, and the labels should not be treated as an independent evaluation set.

## 3. What is still genuinely missing

These generators cannot create or substantiate:
- an original Sentinel-1 SAFE/GRD acquisition and its processing provenance;
- LS-SSDD or any independently collected expert-labelled reference set;
- a verified, trained, licensed SAR model checkpoint;
- measured precision, recall, F1, false-alarm rate, or operational vessel-identification performance;
- a live AIS data provider, receiver, or actual radio coverage.

Those gaps remain visible in config/person1_asset_manifest.json. In particular, the Sentinel-1 and LS-SSDD statuses remain not_downloaded, and the model checkpoint remains not_verified. Do not relabel the generated data as real or use it to claim model accuracy.

## 4. Suggested presentation sequence

1. Show Demo Mode for a predictable UI-only walkthrough.
2. Switch to LIVE and show the generated ten-record dataset coming from the backend API, including scene provenance, evidence, filters and exports.
3. Select a candidate and explain how AIS status and review priority are computed by the backend.
4. Show one generated GeoTIFF and its annotation formats in the Person 1 workstream.
5. State clearly that these generated assets validate software integration, not operational accuracy.
