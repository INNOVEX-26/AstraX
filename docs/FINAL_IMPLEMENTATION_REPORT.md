# AstraX final implementation report

Date: 2026-11-21

Integration branch: `codex/astraX-completion`

Base: fetched `origin/main` at `6f646d9`

## Result

The existing AstraX workstreams were integrated and extended. The shared API now accepts unknown scene provenance and missing acquisition time, the backend owns AIS and review-priority results, evidence can move from Person 1 into controlled backend storage, and the existing dashboard has a live API mode beside isolated synthetic demo data. Satellite ROI, polarization association, and plugin contracts were strengthened. The local suites pass; real-source processing authenticity, live service operations, and remote CI remain unverified. This branch is not merged or pushed.

## What was already present

- Person 1 already had Sentinel product inspection, SNAP processing, ROI planning, CFAR, optional YOLO, tiling, candidate reports, evidence crops, review overlays, and Copernicus catalogue/download support.
- Person 2 already had FastAPI, SQLAlchemy/SQLite, AIS CSV/coverage loading, matching, and a review score, but lacked the complete read/evidence API and did not accept Person 1's unknown metadata.
- Person 3 already had the React/Vite/Leaflet dashboard, map, filters, detection details, and DEMO/LIVE controls.

## Branch integration

- Backend head `49f3562` was merged with ordinary merge commit `34bc1a0`.
- Frontend head `f0e2e74` was merged with ordinary merge commit `93b6071`.
- The `codex/audit-hardening` head `ea4c861` and all inspected team heads have backup refs. The audit-hardening ROI/SNAP changes were already represented on the fetched main line. The existing Person 1 satellite branch was preserved rather than replaced.
- Implementation commits: `fdffe53`, `f5b233b`, `98f4bf7`, and `23363a3`. The final documentation/CI milestone is the current final report commit on this branch; the exact tip is also shown in the delivery message.

## Implemented changes

### Shared API and backend

- Documented API v1 endpoints and request schema; accepted `UNKNOWN` provenance and nullable acquisition time/CRS without inventing timestamps.
- Added bounded detection list filters, individual detail, dashboard summary, and consistent 404/conflict/validation errors.
- Kept AIS statuses distinct. Missing time or unusable coverage produces `AIS_DATA_UNAVAILABLE`; only usable observations with applicable declared coverage can produce `UNMATCHED_CANDIDATE`. AIS matching reports candidate count, source, reason, and supported same-vessel interpolation details.
- Made the backend authoritative for review priority. Legacy detector-supplied status/score and CFAR self-confirmation do not grant independent corroboration. Compatibility score fields remain during transition.
- Added PNG evidence upload, signature/size validation, generated IDs, scene/detection/provenance ownership checks, metadata retrieval, and controlled image retrieval. The connector uploads evidence before the idempotent batch; retries keep pending state.
- Added additive SQLite schema migration tests. Existing rows are retained; legacy duplicate detection IDs receive a deterministic global ID while the old value is retained as source ID.

### Satellite workflow and extension contracts

- Added local UTM selection based on actual scene location, including Norway/Svalbard zone exceptions and southern hemisphere handling. SAFE directories as well as ZIP products can be inspected. SNAP target CRS derives from source metadata unless explicitly supplied.
- Retained CFAR and tile overlap/duplicate suppression. Candidate reports now retain polarization measurements, and VV/VH associations use footprint overlap or a configurable center-distance bound while preserving every source record. Association is not treated as independent corroboration.
- Added typed `SatelliteProvider`, `Preprocessor`, `DetectorPlugin`, `AISProvider`, and `ReviewStrategy` interfaces; metadata/config checks, entry-point discovery, standardized candidates, and a synthetic example detector with conformance tests.
- Updated Person 1 batch export to namespace IDs, preserve source IDs/provenance, and transfer PNG crops rather than presenting NPY arrays as browser images.

### Frontend, CI, and project preparation

- Preserved the existing visual dashboard. LIVE mode reads health, detections, summary, AIS status, detail, and evidence routes; DEMO stays separately labeled `SYNTHETIC DEMO DATA — NOT LIVE VESSEL TRACKING`.
- Added a direct Leaflet map component with status markers, selection, fit/focus, legend, OSM attribution, and tile error reporting. It replaced `react-leaflet`; see [third-party licence review](THIRD_PARTY_LICENSES.md).
- Added frontend service/map/App tests, `.env.example`, CI workflows for all workstreams and synthetic integration, project setup and contribution documents, and an unselected MIT/Apache/GPL licence proposal.
- Removed the tracked root Node dependency tree and redundant root npm manifest, malformed `frontend/.,env`, and an unreferenced hero asset. The local `node_modules` installations and local hero file were preserved.

## Files added and modified

- Backend: modified `backend/app/api/{ais.py,detections.py}`, schemas, SQLAlchemy models, database migration/bootstrap, configuration, AIS matcher/store and review scorer; added `backend/app/api/evidence.py` and tests for reads, evidence, migrations, and synthetic end-to-end flow; replaced `backend/requirements.txt` with direct pinned dependencies.
- Satellite: modified `person1_app/{cli.py,detection.py,integration.py,roi.py,snap.py}` and candidate B runner; added `geo.py`, `polarization.py`, and `plugins/{contracts,registry,conformance,example_detector}.py`; added ROI, polarization, connector, and plugin tests.
- Frontend: rewired `src/App.jsx` and `src/services/api.js`; added `src/components/MaritimeMap.jsx`, API/App/map tests, test setup, Vitest configuration, and `.env.example`; updated dashboard CSS, synthetic demo records, lockfile, and README.
- Project/automation: added root README, contributor guide, code of conduct, security guide, licence proposal, architecture/setup/API/schema/plugin/testing/licence/limitations docs, and four GitHub Actions workflows. The final reports are [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md), [REPOSITORY_CHANGELOG.md](REPOSITORY_CHANGELOG.md), and [REMAINING_LIMITATIONS.md](REMAINING_LIMITATIONS.md).

## Tests and verification

See [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md). Local results: Person 1 **122 passed**, backend **175 passed**, frontend **7 passed**, frontend lint passed, production build passed, JSON schema parsed, and the existing Candidate B BigTIFF was inspected read-only. Its scene-validation status is `PASS_WITH_WARNINGS`; its receipt distinguishes failed native SNAP output from a completed derivative BigTIFF receipt. No original SAFE was located, so source identity and containment in the actual scene remain unverified. A separate LIVE API smoke loaded the frontend service module through Vite SSR against a running Uvicorn process backed by a temporary database. No test failed or was skipped. Warnings and non-exercised integrations are listed in that report.

## Database, dependencies, and settings

- SQLite is migrated in place without deleting the database. Scene acquisition time and CRS can be null. Detection ID uniqueness is global. AIS explanation fields and evidence metadata are persisted; new evidence bytes are stored beneath `ASTRAX_EVIDENCE_DIR` under generated names.
- Backend dependencies are pinned in `backend/requirements.txt`, including `python-dotenv` for Uvicorn `--env-file`. Frontend tests use Vitest/Testing Library/jsdom; Leaflet is the map dependency. Person 1 exposes its optional YOLO extra but no checkpoint is included.
- Backend settings are listed in `backend/.env.example`: `DATABASE_URL`, `FRONTEND_ORIGIN`, AIS file/coverage paths, batch/result/upload limits, AIS match radius/time window, and review threshold. Person 1 connector settings are in `person1_satellite_app/.env.example` (`MARITIME_BACKEND_URL`, `MAX_EVIDENCE_BYTES`); catalogue access may use process-local `CDSE_ACCESS_TOKEN`. Frontend uses `VITE_API_BASE_URL` in `frontend/.env.example`. Never commit actual `.env` files or credentials.

## Run the complete local application

In separate PowerShell terminals:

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

Person 1 is an offline processing/connector package. In another terminal, install and inspect its CLI with:

```powershell
cd person1_satellite_app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
person1-satellite --help
```

Optional SNAP commands require ESA SNAP and an available source SAFE. See [DEVELOPER_SETUP.md](DEVELOPER_SETUP.md) before processing; use a new output directory to protect existing data.

## Git delivery

The final work is on `codex/astraX-completion`. It is ahead of fetched `origin/main`; no force push, push, merge to main, branch deletion, or repository visibility change was made. The implementation milestone hashes are listed above and in [REPOSITORY_CHANGELOG.md](REPOSITORY_CHANGELOG.md). The final documentation commit is the branch tip reported with this delivery.
