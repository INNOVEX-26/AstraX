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
Copy-Item .env.example .env
npm run dev
```

Open the Vite URL printed by the dev server (normally `http://127.0.0.1:5173`). The frontend's API base URL defaults to `http://127.0.0.1:8000`. The sample AIS files are synthetic and are not live tracking data.

The backend creates `backend/maritime.db` by default and stores PNG evidence under `backend/var/evidence`. Set `DATABASE_URL`, `ASTRAX_EVIDENCE_DIR`, or the other documented settings in `backend/.env` to use alternate local paths. Do not use this unauthenticated local configuration on a network-facing deployment.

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

See [docs/PRESENTATION_RUNBOOK.md](docs/PRESENTATION_RUNBOOK.md) for the five-step guided Demo Mode walkthrough, local preflight, safe presentation language, and fallback steps.

## Architecture and contributions

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API_CONTRACT.md](docs/API_CONTRACT.md), and [docs/PLUGIN_DEVELOPMENT.md](docs/PLUGIN_DEVELOPMENT.md). Contribution rules are in [CONTRIBUTING.md](CONTRIBUTING.md). No project licence has been selected; see [LICENSE_PROPOSAL.md](LICENSE_PROPOSAL.md).

## Status

This is a research prototype. The current repository has no production authentication, no claim of operational maritime surveillance, and no verified real-scene performance benchmark. See [docs/REMAINING_LIMITATIONS.md](docs/REMAINING_LIMITATIONS.md) for verified status and outstanding work.
