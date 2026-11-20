# Person 1 Satellite AI Application — Package 1

**Package 1: Satellite ingestion and preprocessing**  
This is the first executable package in Person 1's application. It is designed for Windows + Python 3.11 and prepares Sentinel-1 GRD products for the later detection, geospatial and backend-integration packages.

## What this package does

- Identifies Sentinel-1 `.SAFE` folders and SAFE ZIP archives by checking for `manifest.safe`.
- Inventories Sentinel-1 inputs and GeoTIFF files in the raw data folder.
- Inspects GeoTIFF dimensions, bands, CRS, bounds, pixel resolution, NoData values and sampled statistics.
- Creates non-destructive grayscale quicklook PNGs using percentile stretching.
- Generates and runs an ESA SNAP GPT graph for Sentinel-1 GRD preprocessing:
  1. Apply Orbit File
  2. Thermal Noise Removal
  3. Remove GRD Border Noise
  4. Radiometric Calibration to Sigma0
  5. Range-Doppler Terrain Correction
  6. Write GeoTIFF
- Retains Sigma0 in **linear units** (does not convert to dB) and retains ocean pixels (`nodataValueAtSea=false`).
- Saves SNAP command logs and the processing graph for debugging/audit.

This package does **not** detect ships yet. Ship detection is Package 2. It also does not claim a SAFE file is calibrated just because it can inspect the product. Calibration state must be established from processing history or by running the SNAP workflow.

## Workspace

```text
person1_satellite_app/
├── person1_app/             # Python application modules
├── config/                  # Local configuration
├── data/
│   ├── satellite/raw/       # Original SAFE/ZIP data — never modified
│   ├── satellite/processed/ # Preprocessed GeoTIFF output
│   ├── dataset/LS-SSDD/     # Ship dataset for later model work
│   └── ais/                 # AIS test data (owned by backend teammate)
├── ml/weights/              # Checkpoints (later package)
├── outputs/previews/        # Quicklook images
├── outputs/evidence/        # Evidence crops (later package)
├── reports/                 # JSON inventory and raster reports
├── logs/                    # Logs
├── snap_graphs/              # Generated SNAP XML graphs
└── tests/                    # Automated tests
```

## Install on your Windows laptop

Open PowerShell in the extracted `person1_satellite_app` folder. Since your machine already has Python 3.11 and a Person 1 virtual environment, reuse it if it is inside your main `MARITIME-AI` project. If not, create a venv in this folder:

```powershell
py -3.11 -m venv .venv-person1
.\.venv-person1\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv-person1\Scripts\python.exe -m pip install -r requirements.txt
```

If you have already installed the requirements in the main project environment, do not create a second environment; activate/reuse the existing one and install only missing packages.

## Commands

Run these from the application root:

### 1. Inventory the raw data folder

```powershell
python -m person1_app scan --input-dir data\satellite\raw --report reports\satellite_inventory.json
```

### 2. Identify one downloaded SAFE/ZIP/GeoTIFF

```powershell
python -m person1_app identify --input "data\satellite\raw\YOUR_PRODUCT.SAFE"
```

### 3. Inspect a preprocessed GeoTIFF

```powershell
python -m person1_app inspect --input data\satellite\processed\sentinel1_sigma0.tif --report reports\raster_inspection.json
```

### 4. Create a quicklook image

```powershell
python -m person1_app preview --input data\satellite\processed\sentinel1_sigma0.tif --output outputs\previews\sentinel1_preview.png --band 1
```

### 5. Run SNAP preprocessing

First install ESA SNAP Desktop and confirm that the Graph Processing Tool exists. A common Windows path is `C:\Program Files\esa-snap\bin\gpt.exe`, but use the actual path on your laptop.

```powershell
python -m person1_app snap-process `
  --input "data\satellite\raw\YOUR_PRODUCT.SAFE" `
  --output "data\satellite\processed\sentinel1_sigma0.tif" `
  --gpt "C:\Program Files\esa-snap\bin\gpt.exe" `
  --polarizations VV,VH `
  --resolution-m 20 `
  --target-crs EPSG:32644
```

The default `EPSG:32644` is for the Chennai-area example (UTM zone 44N). Select the suitable UTM CRS for the actual scene. For other areas, do not blindly retain this default. Use `--polarizations VV` if your selected product only contains VV; use `VV,VH` for the recommended dual-polarization product.

The command writes:
- `sentinel1_sigma0.tif` — calibrated and terrain-corrected output
- `sentinel1_sigma0_snap_graph.xml` — exact SNAP graph used
- `sentinel1_sigma0_snap.log` — command output and diagnostics

SNAP may need internet access to obtain orbit files and DEM tiles. The first run can take time and use substantial disk/RAM. Keep the original SAFE file untouched. Do not run simultaneous SNAP jobs on the same laptop.

## Run automated tests

```powershell
python -m pytest -q
```

Tests use synthetic SAFE folders, ZIP archives and synthetic GeoTIFFs. They do not require SNAP or a real Copernicus download.

## Test boundary / honest status

The code and its tests validate package behaviour, data handling, XML generation and the SNAP subprocess contract. SNAP itself is an external ESA program and is not installed in this build environment, so the actual SNAP graph has **not** been executed against your Sentinel-1 product here. Before relying on it tomorrow, run it once on your laptop and inspect its output/log. If GPT reports an unsupported operator parameter for your installed SNAP version, preserve the log and we can adjust the graph.

## Sources and technical notes

- ESA STEP tutorial: Sentinel-1 GRD preparation steps including Thermal Noise Removal, Apply Orbit File, Calibration and Terrain Correction: https://step.esa.int/docs/tutorials/S1TBX%20Time-series%20analysis%20with%20Sentinel-1.pdf
- SNAP GRD processing workflow reference (Apply Orbit File, Thermal Noise Removal, Border Noise Removal, Calibration, optional speckle filter, Terrain Correction): https://github.com/ffilipponi/Sentinel-1_GRD_preprocessing
- Copernicus Sentinel-1 GRD processing overview: https://documentation.v1.dataspace.copernicus.eu/APIs/SentinelHub/Data/S1GRD.html

## Next package

Package 2 will add image tiling and the ship-detection engine (CFAR baseline plus pluggable SAR-specific YOLO). It will only be started after Package 1 is reviewed and you approve.
