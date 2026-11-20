# Repository audit

## Baseline and branch strategy

The requested workspace was `C:\Users\ashwi\PycharmProjects\WelcomeScreen\AstraX`. At the start of the audit, its worktree was clean on local `main` at `a481c38`. The configured `origin` was `https://github.com/INNOVEX-26/AstraX`. Fetch completed without changing the worktree; it advanced `origin/main` to `6f646d9`.

Before integration, backup refs were created for the fetched heads: `backup/main-local`, `backup/main-fetched`, `backup/codex-audit-hardening`, `backup/backend`, `backup/person3-frontend`, `backup/frontend-base`, and `backup/person1-satellite`. No reset, clean, force-push, or branch deletion was used. Work proceeded on `codex/astraX-completion`.

## Workstream findings

| Workstream | Head inspected | Existing work | Integration result |
| --- | --- | --- | --- |
| Satellite / Person 1 | `3954ff1`; audit hardening `ea4c861`; fetched main `6f646d9` | Ingestion, SNAP processing, ROI planning, CFAR, tiling, optional YOLO, review overlay, scene validation, catalogue client, and tests were already present. The audit-hardening line contains ROI and SNAP resource/receipt work. | Kept the existing package, added API evidence transfer, plugin interfaces, polarization association, and tests. No local real-scene product was overwritten. |
| Backend / Person 2 | `49f3562` | FastAPI, SQLAlchemy/SQLite, sample AIS data and coverage, batch ingestion, AIS matcher, and review scoring were present. Read APIs/evidence transfer were incomplete and the connector schema differed on unknown provenance/time. | Ordinary merge into integration branch; compatibility and read/evidence APIs added. |
| Frontend / Person 3 | `f0e2e74` | Existing React/Vite/Leaflet dashboard with demo/live UI, filters, map, and details. | Ordinary merge into integration branch; live API wiring and tests completed. Tracked dependency artifacts and malformed `frontend/.,env` were removed from the index/repository while installed dependencies were preserved locally. |

The backend branch's 1034-byte requirements file was not valid as a practical Python 3.11 install set: it pinned unavailable/future numerical versions and included transitive packages. It was replaced with direct runtime/test dependencies. Frontend `node_modules` had 278 tracked files; these were removed from Git's index, not recursively deleted from the local workspace. A root package manifest existed only to duplicate `react-leaflet`; it was removed because the frontend owns its own package manifest and lockfile.

## Local satellite outputs inspected

The expected local repository path was confirmed. Ignored Candidate B artifacts include two VV/VH GeoTIFFs, VV/VH previews, detection reports, SNAP graphs/log, processing receipts, raster inspection, and scene validation. The derivative `Candidate_B_verified_BigTIFF_VV_VH.tif` was opened read-only: it is a 5001 × 5001 two-band Float32 GeoTIFF with `Sigma0_VV`/`Sigma0_VH`, EPSG:32644, and 10 m pixel spacing. Its scene-validation report is `PASS_WITH_WARNINGS`; the candidate receipt records native SNAP output receipt state `FAILED`, while the derivative receipt records completion and all-window reads. No original SAFE product was found in the raw input folder. The metadata includes an operator-declared `REAL` provenance but the source product cannot be authenticated here, and the validation report warns that preprocessing history was not independently evidenced. This artifact is therefore documented as an existing real-scene candidate output, not as independently verified source-to-ROI processing. SNAP was not rerun and no output was overwritten.

## Baseline tests

Before implementation, the Person 1 suite passed with **113 passed and 75 warnings** when run from `person1_satellite_app/`. The warnings were primarily Rasterio/Affine pending deprecations. The frontend/backend baseline was incomplete because the workstreams had not yet been integrated and the malformed backend dependency pins prevented a clean isolated install.

## Branch comparison and integration

Remote `backend` and `person3-frontend` diverged from the then-current main and were not merged blindly into `main`. Their original heads are preserved by backup refs and were merged normally into this new integration branch with merge commits. `codex/audit-hardening` is preserved and its ROI/SNAP work is present in the fetched main line. Branch heads were not rewritten. No remote push or main merge was performed.

## Audit limitations

The remote GitHub Actions status was not queried after local changes. The private repository's visibility and any owner-level policy remain unchanged. No licence or model/dataset rights were assumed.
