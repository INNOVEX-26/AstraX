# Land and coastline screening

GarudaNetra can annotate SAR detections against the Global Self-consistent, Hierarchical, High-resolution Geography Database (GSHHG) version **2.3.7**. The source distribution documents this release as 2017. The tool uses only the high-resolution (`h`) **Level 1** polygons, which represent land boundaries. It does not treat lake or other hierarchy levels as ocean coastlines.

GSHHG source: <https://www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip>. Preserve the supplied attribution and GNU Lesser General Public License (LGPL); see `GSHHG_DATASET_INFO.txt` created with the local data. GSHHG is a third-party dataset, not included in this repository. Its 2017 coastline representation can omit newer construction, reclamation, erosion, small islands, and local shoreline changes.

## Install

From `person1_satellite_app`:

```powershell
.\.venv-person1\Scripts\python.exe -m pip install -e ".[test]"
```

The geospatial feature requires Shapely and PyShp (`import shapefile`), in addition to the project's Rasterio, NumPy, and PyProj dependencies. The package requirements add `shapely>=2.0,<3` and `pyshp>=2.3,<3`.

## Prepare data

Downloading is explicit; application startup and tests never download data:

```powershell
python -m person1_app prepare-gshhg --download --data-dir data\geospatial\gshhg
```

The downloader checks HTTP success and archive size, rejects unsafe ZIP paths, inspects the archive layout, and extracts only the `GSHHS_h_L1` shapefile components (`.shp`, `.shx`, `.dbf`, and available projection/encoding sidecars). The expected path is `data/geospatial/gshhg/GSHHS_shp/h/GSHHS_h_L1.shp`. Data files under this directory are ignored by Git. To validate/use a dataset already present, omit `--download`.

For Candidate B, the explicit Python download attempt stopped on TLS certificate verification (`CERTIFICATE_VERIFY_FAILED`). The certificate check was not disabled. The same official HTTPS archive was downloaded with Windows `curl.exe`, then extracted by the safe extraction utility and checked locally:

```powershell
curl.exe -fL --retry 3 --max-time 600 --output outputs\real_validation\<run>\gshhg-shp-2.3.7.zip https://www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip
python -c "from person1_app.coastline import extract_gshhg_level1; print(extract_gshhg_level1(r'outputs\real_validation\<run>\gshhg-shp-2.3.7.zip', r'data\geospatial\gshhg'))"
python -m person1_app prepare-gshhg --data-dir data\geospatial\gshhg
python scripts\validate_gshhg_dataset.py --archive outputs\real_validation\<run>\gshhg-shp-2.3.7.zip --shapefile data\geospatial\gshhg\GSHHS_shp\h\GSHHS_h_L1.shp --output outputs\real_validation\<run>\gshhg_integrity_validation.json
```

The real archive passed ZIP CRC checks; PyShp read all 144,749 Level-1 feature geometries. The extracted `GSHHG_DATASET_INFO.txt` records source URL, version, hierarchy, 2017 attribution, and LGPL. The downloaded global dataset is not committed.

Preparation and screening refuse to overwrite existing extracted files and reports. Screening can reuse an existing mask only when its raster alignment, shoreline source, dataset version, and buffer match the current request; otherwise it reports an error. Choose a new report path for each run.

## Create a land mask and screen reports

```powershell
python -m person1_app screen-detections `
  --raster "outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif" `
  --detections "outputs\real_validation\candidate_B_20261121_054115\vv_min3.json" `
  --shoreline-shp "data\geospatial\gshhg\GSHHS_shp\h\GSHHS_h_L1.shp" `
  --output "outputs\real_validation\<run>\vv_min3_screened.json" `
  --mask-output "outputs\real_validation\<run>\land_shoreline_mask.tif" `
  --shoreline-buffer-m 1000
```

Run the command independently for the VH report, using a distinct screened report output. A matching mask can be reused by both runs:

```powershell
python -m person1_app screen-detections `
  --raster "outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif" `
  --detections "outputs\real_validation\candidate_B_20261121_054115\vh_min3.json" `
  --shoreline-shp "data\geospatial\gshhg\GSHHS_shp\h\GSHHS_h_L1.shp" `
  --output "outputs\real_validation\<run>\vh_min3_screened.json" `
  --mask-output "outputs\real_validation\<run>\land_shoreline_mask.tif" `
  --shoreline-buffer-m 1000
```

The first run creates a one-band GeoTIFF aligned to the input raster's dimensions, affine transform, and CRS. The raster CRS must be projected in metres. Geometry is read from only geographically intersecting shapefile records, then transformed and clipped to the raster extent plus buffer.

Mask values are `0 OPEN_WATER`, `1 LAND`, `2 SHORELINE_ZONE`, and `255 NODATA`. The shoreline zone is a buffer **outside** the land geometry; it does not cover inland land. The default is 1,000 m and `--shoreline-buffer-m` changes it. A footprint intersection with land takes precedence; otherwise a candidate within the buffer from land is shoreline zone, and a candidate farther away is open water. The mask and candidate annotation use the same projected land geometry and distance threshold.

Each original detection is retained with a separate `coastal_screening` annotation. A valid WGS84 footprint is preferred; when absent, a checked geographic center is used. Invalid/missing geometry is `UNCLASSIFIED`; candidates that do not intersect the raster extent are `OUTSIDE_RASTER`. The output retains other report fields, adds per-class summary counts, source/version/license metadata, parameters, warnings, and skipped-feature counts.

Screening describes geographic context only. `OPEN_WATER` does not establish that a candidate is a vessel, and coastline screening does not establish vessel identity. Detection candidates remain experimental and require independent validation.

## VV/VH evidence overlays

The overlay command now infers the band from the report's `band` field, falling back to Band 1 for older reports, and supports `--band` to override it. For example:

```powershell
python -m person1_app overlay --raster "outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif" --detections "outputs\real_validation\<run>\vv_min3_screened.json" --output "outputs\real_validation\<run>\vv_overlay.png" --crops-dir "outputs\real_validation\<run>\evidence_vv"
python -m person1_app overlay --raster "outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif" --detections "outputs\real_validation\<run>\vh_min3_screened.json" --output "outputs\real_validation\<run>\vh_overlay.png" --crops-dir "outputs\real_validation\<run>\evidence_vh"
```

Use `--band 1` or `--band 2` when a report lacks a band field or when correcting an old report. Both the scene preview and every evidence crop are read from the selected band. The source raster and source detection JSON are read-only.
