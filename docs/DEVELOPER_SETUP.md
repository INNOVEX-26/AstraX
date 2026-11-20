# Developer setup

## Supported local runtimes

- Python 3.11 (Person 1 package supports `>=3.11,<3.14`; CI currently pins 3.11).
- Node.js 22.12 or later for the Vite 8 toolchain.
- ESA SNAP GPT is optional for Sentinel-1 preprocessing.

## Run all three applications

Create isolated environments and start the backend and frontend in separate terminals:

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

```powershell
cd person1_satellite_app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
python -m pytest -q
person1-satellite --help
```

The API is normally available at `http://127.0.0.1:8000` and Vite at `http://127.0.0.1:5173`. The frontend reads `VITE_API_BASE_URL`. Backend variables and local defaults are listed in `backend/.env.example`; copy it for local changes and never commit `.env`.

## Sample data and outputs

The checked-in AIS sample and coverage are synthetic. Runtime database and evidence defaults are `backend/maritime.db` and `backend/var/evidence`. The Person 1 outputs/reports/data folders are ignored. Keep real SAFE products, raster outputs, logs that may contain private paths, and model weights outside version control.

## SNAP and Copernicus

Use the CLI's `identify`, `scene-footprint`, `roi-process`, `validate-scene`, and `snap-process` commands as appropriate. A readable TIFF alone does not verify SNAP completion: inspect the process receipt, log, graph, raster report, CRS, dimensions, band names, and ROI containment. Do not overwrite existing products; select a new output directory. Copernicus downloads require user credentials and are not exercised by the synthetic CI fixture.
