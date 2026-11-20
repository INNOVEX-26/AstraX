# Final test report

Run date: 2026-11-21. These are local results from the integration worktree. No remote GitHub Actions result is claimed.

## Test results

| Workstream | Command | Result | Warnings / skips |
| --- | --- | --- | --- |
| Person 1 satellite app | `python -m pytest -q` from `person1_satellite_app/` | 122 passed, 0 failed | 89 warning records, mainly Rasterio/Affine pending deprecations; 0 skipped |
| Backend | `python -m pytest -q` from `backend/` | 175 passed, 0 failed | 7 warning records: Starlette/httpx test-client deprecation and Rasterio/Affine pending deprecations; 0 skipped |
| Frontend | `npm test -- --reporter=dot` from `frontend/` | 7 passed across 3 files, 0 failed | 0 test warnings; 0 skipped |
| Frontend lint | `npm run lint` | Passed | 0 reported |
| Frontend production build | `npm run build` | Passed with Vite 8.3.8 | 0 build warnings |
| Dependency install | `npm ci` | 228 packages installed | npm reported the upstream `whatwg-encoding@3.1.1` deprecation; no install failure |

Across the three suites, 304 tests passed, with no failures or skipped tests. The backend suite includes the synthetic raster-to-CFAR-to-evidence-to-API workflow; it is not a real satellite accuracy result.

## Environment and additional checks

- Python 3.11.9 for Person 1 and backend; backend dependencies were installed from `backend/requirements.txt` in an isolated backend virtual environment.
- Node.js 24.19.0 and npm 11.17.0; Vite 8.3.8 and Vitest 4.1.12.
- `docs/schemas/api-v1-batch.schema.json` parsed successfully as JSON.
- Existing ignored `outputs/roi_products/candidate_B/Candidate_B_verified_BigTIFF_VV_VH.tif` was opened read-only with Rasterio. It reports 5001 × 5001 pixels, two Float32 bands (`Sigma0_VV`, `Sigma0_VH`), EPSG:32644, and 10 m pixel spacing; `scene_validation.json` says `PASS_WITH_WARNINGS`. The candidate receipt marks the native SNAP output receipt `FAILED` while the derivative BigTIFF receipt records completion. The original SAFE is absent, so this metadata check does not authenticate the source or prove source-scene containment.
- Started Uvicorn with a unique temporary `.env` and temporary SQLite database. Submitted one synthetic unknown-time/unknown-provenance batch, then loaded the frontend `services/api.js` module through Vite SSR with `VITE_API_BASE_URL` pointed at that running server. Health, filtered detections, detail, summary, and AIS-status requests all returned the expected data; the detection remained `AIS_DATA_UNAVAILABLE` with the explicit missing-time explanation. The temporary service was stopped after the smoke check.

## Reproduction commands

```powershell
cd person1_satellite_app
python -m pip install -e ".[test]"
python -m pytest -q
```

```powershell
cd backend
python -m pip install -r requirements.txt
python -m pytest -q
```

```powershell
cd frontend
npm ci
npm run lint
npm test -- --reporter=dot
npm run build
```

## Not exercised

- GitHub Actions has not reported a run for this unpushed branch.
- An interactive browser session and visual verification of LIVE rendering were not automated. The frontend component tests use API-shaped mocks; the separate Vite SSR smoke check exercised the real frontend API module against Uvicorn, and the synthetic integration test called actual FastAPI routes through its test client.
- No Copernicus download or credentials, live AIS feed, SNAP rerun, original SAFE product, verified SAR YOLO checkpoint, third-party plugin, or labelled real-scene benchmark was used.
- Network tile availability was not tested; the map keeps OpenStreetMap attribution and reports tile-load errors.
