# Testing strategy

Run tests within each workstream so optional dependencies and failures remain attributable.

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
npm test
npm run build
```

The backend test suite uses temporary SQLite databases. `test_synthetic_integration.py` creates a deterministic toy GeoTIFF, executes CFAR, writes PNG review crops, exports and uploads a batch, runs backend AIS/review logic, retrieves the record and evidence, and checks fields consumed by the frontend. All rows from this fixture are `SYNTHETIC`; it does not measure real scene accuracy.

The frontend Vitest suite covers API request construction/errors and demo/live separation, loading real-shaped backend responses through mocked API calls. The backend integration test validates the actual API response contract. An interactive browser session against a separately running local API was not part of this automated run.

Warnings are reported rather than suppressed. Current known warnings include Rasterio/Affine pending deprecations and a Starlette deprecation warning around the installed `httpx` test client.
