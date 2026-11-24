# AstraX Maritime Intelligence

AstraX is a modular research application for exploring Sentinel-1 SAR processing, vessel-candidate detection, AIS correlation, and human review. It keeps satellite observations separate from AIS reports. An AIS-unmatched result is a candidate for review; it does not establish a vessel's identity or legality.

The repository contains three working areas:

- `person1_satellite_app/` identifies satellite inputs, prepares Sentinel-1 rasters with SNAP, runs CFAR or optional YOLO candidate detection, creates review overlays and PNG evidence, and exports API v1 batches.
- `backend/` provides FastAPI ingestion and retrieval, SQLite persistence, coverage-aware AIS matching, review-priority scoring, and controlled evidence storage.
- `frontend/` provides the existing React/Leaflet dashboard with isolated DEMO and LIVE modes.

All demo data is marked `SYNTHETIC`. The application does not claim that a bright SAR return is a ship or that declared AIS coverage guarantees radio reception.

## Start the application locally

Use Python 3.11 and Node.js 22.12 or later. Run the backend and frontend in separate terminals.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --env-file .env
```

```powershell
cd frontend
npm ci
Copy-Item .env.development.example .env.development
npm run dev
```

Open the Vite URL printed by the dev server (normally `http://127.0.0.1:5173`). The local `frontend/.env.development.example` points the frontend at the backend at `http://127.0.0.1:8000`. The provided `backend/.env.example` selects the expanded generated fixture pair `data/demo_ais.csv` and `data/demo_ais_coverage.json`; both are SYNTHETIC and are not live tracking data. When no environment file is loaded, the backend retains its original minimal sample AIS defaults for test/backward compatibility.

The `frontend/.env.development.example` is for local development; copy it to `.env.development` so production builds do not load the local API address. Production builds default to same-origin API requests; for separately hosted services, copy `frontend/.env.production.example` to `.env.production` and set `VITE_API_BASE_URL` to the deployed HTTPS API origin before building. Configure the backend with `APP_ENV=production` and `FRONTEND_ORIGIN` set to the exact deployed frontend origin; production mode removes the local development origins and fails at startup if the allowed frontend origin is missing. See the frontend and backend production templates for non-secret examples. Replace example hostnames and configure persistent storage for the hosting platform.

### Populate the integrated LIVE demo

With the backend running using the provided `.env` file (which selects the expanded synthetic AIS fixture paths), open a third terminal:

```powershell
cd backend
python scripts/seed_synthetic_demo.py --base-url http://127.0.0.1:8000
```

This creates three synthetic scene previews and ten evidence PNGs, uploads the evidence through the normal API, and ingests three idempotent batches containing ten SYNTHETIC candidate records. Refresh the dashboard in LIVE mode. The data is stored in the backend database and evidence directory. Re-running the command is safe for the same database because evidence uploads are content-deduplicated and batch IDs are idempotent. Use a fresh database to reset the demo. The seeder refuses to proceed if the expected synthetic AIS source is not loaded.

The backend creates `backend/maritime.db` by default and stores PNG evidence under `backend/var/evidence`. Set `DATABASE_URL`, `ASTRAX_EVIDENCE_DIR`, or the other documented settings in `backend/.env` to use alternate local paths. Do not use this unauthenticated local configuration on a network-facing deployment.

## Generate the Person 1 SAR-style smoke-test pack

```powershell
cd person1_satellite_app
python -m pip install -e ".[test]"
python scripts/create_synthetic_training_pack.py --output-dir data/synthetic_demo_pack
```

The default pack contains six georeferenced two-band Float32 GeoTIFFs, VV/VH-style bands, preview PNGs, generated geometric target labels in Pascal VOC, YOLO and COCO formats, train/validation/test splits, and a manifest. All files are SYNTHETIC and are intended for software smoke tests and CFAR parameter exploration only. They are not Sentinel-1 products, LS-SSDD, expert annotations, or a model-accuracy benchmark. The generator does not create or claim trained model weights.

## Satellite application

```powershell
cd person1_satellite_app
python -m pip install -e ".[test]"
python -m pytest -q
person1-satellite --help
```

SNAP GPT and Copernicus account access are optional external integrations. Use separate output directories for new processing. The repository does not contain Sentinel SAFE archives or large processed scenes.

## Tests

See [docs/TESTING.md](docs/TESTING.md) for focused and repository-level commands. The synthetic integration test creates a clearly labelled toy raster, runs CFAR, writes PNG evidence, uploads it through the connector, and exercises backend retrieval. It is not evidence of real-scene detection performance.

## Presentation readiness

See [docs/NEXUS_DEMO_READINESS.md](docs/NEXUS_DEMO_READINESS.md) for a capability matrix, seven-minute demo flow, jury Q&A, and pre-demo checklist.

See [docs/PRESENTATION_RUNBOOK.md](docs/PRESENTATION_RUNBOOK.md) for the five-step guided Demo Mode walkthrough, the populated ten-candidate LIVE demo seeder, local preflight, safe presentation language, and fallback steps. See [docs/SYNTHETIC_DATA_GUIDE.md](docs/SYNTHETIC_DATA_GUIDE.md) for generated assets and their limitations.

## Architecture and contributions

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API_CONTRACT.md](docs/API_CONTRACT.md), and [docs/PLUGIN_DEVELOPMENT.md](docs/PLUGIN_DEVELOPMENT.md). Contribution rules are in [CONTRIBUTING.md](CONTRIBUTING.md). No project licence has been selected; see [LICENSE_PROPOSAL.md](LICENSE_PROPOSAL.md).

## Status

This is a research prototype. The current repository has no production authentication, no claim of operational maritime surveillance, and no verified real-scene performance benchmark. See [docs/REMAINING_LIMITATIONS.md](docs/REMAINING_LIMITATIONS.md) for verified status and outstanding work.
