# Candidate annotation and local backend workflow

## Human annotation package

The package builder creates a reproducible stratified sample, not ground truth. For each selected candidate it records the source detection ID, scene and polarization, geographic and pixel coordinates, pixel bounding box, VV/VH evidence PNG, larger raster context PNG, coastline class and distance, detector parameters, review score and reasons, sample-selection reasons, and initially empty human label/annotator/time/notes fields. The selected sample includes open-water and shoreline-zone strata, high and low review priority, small and larger components, close VV/VH pairs, and VV-only/VH-only examples.

Run from `person1_satellite_app` with the raster and screened reports as immutable inputs:

```powershell
python scripts\create_annotation_package.py `
  --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif `
  --vv outputs\real_validation\<run>\vv_min3_screened.json `
  --vh outputs\real_validation\<run>\vh_min3_screened.json `
  --vv-ranked outputs\real_validation\<run>\vv_min3_ranked.json `
  --vh-ranked outputs\real_validation\<run>\vh_min3_ranked.json `
  --associations-20m outputs\real_validation\<run>\vv_vh_associations_20m.json `
  --scene-metadata outputs\roi_products\candidate_B\scene_metadata.json `
  --output-dir outputs\real_validation\<run>\annotation_package
```

Open `annotation_package/index.html` locally. Labels are `CONFIRMED_SHIP`, `NON_SHIP`, `UNCERTAIN`, or `NOT_ASSESSABLE`. Nothing is auto-labelled. The page stores work in that browser's local storage until the analyst exports `candidate_annotations.json`; retain that export with the manifest. This workflow is for visual review only and is not a substitute for external truth or independent analyst agreement.

Candidate B has a 111-record sample (53 VV, 58 VH) with 0 human labels. `ground_truth_complete` remains false. The evaluator therefore leaves population precision, recall, F1, false-positive rate and false-negative rate null. With labels present, `CONFIRMED_SHIP` and `NON_SHIP` enter the confusion matrix; uncertain, not-assessable and unlabelled records are counted separately. A candidate-only sample cannot reveal missed ships, so even a sample confirmation ratio is explicitly not a population estimate.

```powershell
python scripts\evaluate_annotations.py `
  --manifest outputs\real_validation\<run>\annotation_package\candidate_annotations.json `
  --output outputs\real_validation\<run>\annotation_evaluation.json
```

The evaluator reports confusion metrics only when the manifest explicitly states an exhaustive/complete ground-truth inventory. Do not set that flag for the current stratified candidate package.

## Candidate ranking and evidence

The local review score uses log-scaled peak/background ratio, component size, and bounding-box compactness. It is a review-priority heuristic, not a detector probability or ship likelihood. Detector confidence, review score/state, coastline classification, cross-polarization association, AIS availability, and human label are separate concepts. Every new imported candidate is `PENDING_REVIEW`; backend candidate ingestion rejects confirmed analyst states.

Band selection uses the report's `band` field (Band 1 VV, Band 2 VH), defaults older reports without a band to Band 1, and permits explicit override:

```powershell
python -m person1_app overlay --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif --detections outputs\real_validation\<run>\vv_min3_screened.json --output outputs\real_validation\<run>\vv_overlay.png --crops-dir outputs\real_validation\<run>\evidence_vv
python -m person1_app overlay --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif --detections outputs\real_validation\<run>\vh_min3_screened.json --output outputs\real_validation\<run>\vh_overlay.png --crops-dir outputs\real_validation\<run>\evidence_vh
```

## Backend contract and AIS isolation

`export-batch` preserves the original `source_detection_id`, includes Band-derived polarization, shoreline class/distance and candidate review reasons/score/state, marks `cfar_confirmed=false`, and scopes backend IDs with VV/VH so reports with the same local ID do not collide. The scene must explicitly be `REAL` only when it comes from the known real raster. PNG review crops are supplied to the evidence uploader. A stable `batch_id` plus identical request body provides idempotent replay. The backend retains provenance and source IDs, exposes evidence endpoints, and supports polarization, coastal class and review-state filters.

Only use a local isolated database for the Candidate B experiment. The following PowerShell example creates a new run directory and empty AIS inputs. Keep the server in one terminal and run the client commands in another:

```powershell
# From the repository root. Replace <run> with a new, unused run name.
$run = "person1_satellite_app\outputs\real_validation\<run>"
$backendRun = Join-Path $run "backend_integration"
New-Item -ItemType Directory -Force -Path $backendRun | Out-Null
$backendRunNative = Join-Path (Get-Location) $backendRun
$backendRunAbsolute = [System.IO.Path]::GetFullPath($backendRunNative).Replace('\', '/')
"mmsi,timestamp_utc,latitude,longitude,sog_knots,cog_deg,source,is_synthetic" |
  Set-Content -Encoding ascii (Join-Path $backendRun "empty_ais.csv")
$env:DATABASE_URL = "sqlite:///$backendRunAbsolute/isolated_real_scene.db"
$env:AIS_CSV_PATH = Join-Path $backendRunNative "empty_ais.csv"
$env:AIS_COVERAGE_PATH = Join-Path $backendRunNative "no_real_ais_coverage.json"
$env:ASTRAX_EVIDENCE_DIR = Join-Path $backendRunNative "evidence"
$env:MAX_DETECTION_RESULTS = "5000"

Push-Location backend
.\.venv-backend\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8012
Pop-Location
```

Before sending, verify `/api/v1/ais/status` returns zero records, `coverage_loaded=false`, and `coverage_declared=false`. Do not use `backend/data/sample_ais.csv`, its synthetic coverage file, or an external backend for a real scene. With no data/coverage, records must report `AIS_DATA_UNAVAILABLE`; that state is neither a match nor an AIS mismatch.

Create band-correct evidence crops first (commands above), then rank each screened report, merge the coastal fields by exact detection ID, and export each batch with explicit REAL provenance:

```powershell
python -m person1_app review --input outputs\real_validation\<run>\vv_min3_screened.json --output outputs\real_validation\<run>\vv_review.json
python -m person1_app review --input outputs\real_validation\<run>\vh_min3_screened.json --output outputs\real_validation\<run>\vh_review.json
python scripts\merge_candidate_review_metadata.py --screened outputs\real_validation\<run>\vv_min3_screened.json --ranked outputs\real_validation\<run>\vv_review.json --output outputs\real_validation\<run>\vv_min3_screened_ranked.json
python scripts\merge_candidate_review_metadata.py --screened outputs\real_validation\<run>\vh_min3_screened.json --ranked outputs\real_validation\<run>\vh_review.json --output outputs\real_validation\<run>\vh_min3_screened_ranked.json
python -m person1_app export-batch --input outputs\real_validation\<run>\vv_min3_screened_ranked.json --output outputs\real_validation\<run>\backend_integration\vv_batch.json --scene-metadata outputs\roi_products\candidate_B\scene_metadata.json --provenance REAL --evidence-dir outputs\real_validation\<run>\evidence_vv
python -m person1_app export-batch --input outputs\real_validation\<run>\vh_min3_screened_ranked.json --output outputs\real_validation\<run>\backend_integration\vh_batch.json --scene-metadata outputs\roi_products\candidate_B\scene_metadata.json --provenance REAL --evidence-dir outputs\real_validation\<run>\evidence_vh
python scripts\validate_local_backend_batches.py --backend-url http://127.0.0.1:8012 --vv-batch outputs\real_validation\<run>\backend_integration\vv_batch.json --vh-batch outputs\real_validation\<run>\backend_integration\vh_batch.json --vv-report outputs\real_validation\<run>\vv_min3_screened.json --vh-report outputs\real_validation\<run>\vh_min3_screened.json --output outputs\real_validation\<run>\backend_integration\integration_validation.json --pending-dir outputs\real_validation\<run>\backend_integration\pending
```

The validation script checks health and AIS isolation before any POST, submits both polarizations twice, verifies idempotent replay, compares source IDs/classifications, and retrieves PNG evidence. Use a new run directory and database for every replay experiment; do not point these commands at the demo database.

The successful local integration run used loopback `127.0.0.1:8012` and a new SQLite database. It ingested 398 VV and 1,200 VH records, retained 1,598 evidence mappings, retrieved PNG evidence for both polarizations, and verified replay returned `idempotent_replay=true` without increasing the unique detection count. All 1,598 records retained REAL satellite provenance, `PENDING_REVIEW`, `cfar_confirmed=false`, and `AIS_DATA_UNAVAILABLE`; the server was stopped after validation. No production endpoint, external AIS service, or synthetic AIS record was used.
