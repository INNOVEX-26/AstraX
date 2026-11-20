# Sentinel-1D: candidate 50 × 50 km ROIs

> A, B and C are options for manual selection only. No default or final ROI was changed. No SNAP processing was started.

## Source geometry and validation

- SAFE product: `S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573`
- SAFE ZIP: `data/satellite/raw/sentinel_scene/S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573.zip`
- Footprint used: intersection of the manifest.safe quadrilateral and convex hull of 231 VV annotation geolocation tie points.
- Each square was created by the existing `plan_roi` implementation and passed complete-square validation against that intersected footprint. All three have 100% of 2,500 km² inside the valid scene footprint.
- The conservative eligible-centre geometry is the intersected footprint inset by 25 km. Each centre lies inside this area; the complete square was also checked individually.
- Dimensions are measured in each candidate's projected CRS. GeoJSON and corner coordinates use WGS84.

## Comparison

| Candidate | Centre (lon, lat) | CRS | Centre-to-coast (approx.) | Land / ocean area (approx.) | Classification |
|---|---:|---|---:|---:|---|
| A | 80.350000, 13.050000 | `EPSG:32644` | 6.8 km | 37.5% / 62.5% | predominantly ocean |
| B | 80.450000, 13.400000 | `EPSG:32644` | 11.8 km | 16.8% / 83.2% | predominantly ocean |
| C | 80.550000, 13.650000 | `EPSG:32644` | 31.4 km | 0.0% / 100.0% | predominantly ocean |

![Annotated candidate preview with coastline and WGS84 grid](roi_candidates_preview.png)

## Candidate details

### Candidate A

- Centre WGS84: **80.350000°E, 13.050000°N**
- Projected CRS: **EPSG:32644**; dimensions: **50000.0 m × 50000.0 m**; area: **2500.000 km²**.
- Footprint check: **100.00%** of the full square (2500.000 km² of 2,500 km²).
- Nearest coastline from the ROI centre: **about 6.8 km**.
- Surface: **predominantly ocean**; sampled land 37.5% and ocean 62.5%.
- Basis: regular 100 × 100 samples at 500 m spacing over the projected square against Natural Earth 10m land polygons. Predominantly ocean/land means at least 60% sampled ocean/land; values between those thresholds are mixed.
- Corners in WGS84 (SW, SE, NE, NW):
  - SW: `80.12022816, 12.82327604`
  - SE: `80.58095314, 12.82441348`
  - NE: `80.58019081, 13.27653535`
  - NW: `80.11862789, 13.27535643`

### Candidate B

- Centre WGS84: **80.450000°E, 13.400000°N**
- Projected CRS: **EPSG:32644**; dimensions: **50000.0 m × 50000.0 m**; area: **2500.000 km²**.
- Footprint check: **100.00%** of the full square (2500.000 km² of 2,500 km²).
- Nearest coastline from the ROI centre: **about 11.8 km**.
- Surface: **predominantly ocean**; sampled land 16.8% and ocean 83.2%.
- Basis: regular 100 × 100 samples at 500 m spacing over the projected square against Natural Earth 10m land polygons. Predominantly ocean/land means at least 60% sampled ocean/land; values between those thresholds are mixed.
- Corners in WGS84 (SW, SE, NE, NW):
  - SW: `80.21982394, 13.17334978`
  - SE: `80.68120341, 13.17433798`
  - NE: `80.68060733, 13.62645264`
  - NW: `80.21836532, 13.62542928`

### Candidate C

- Centre WGS84: **80.550000°E, 13.650000°N**
- Projected CRS: **EPSG:32644**; dimensions: **50000.0 m × 50000.0 m**; area: **2500.000 km²**.
- Footprint check: **100.00%** of the full square (2500.000 km² of 2,500 km²).
- Nearest coastline from the ROI centre: **about 31.4 km**.
- Surface: **predominantly ocean**; sampled land 0.0% and ocean 100.0%.
- Basis: regular 100 × 100 samples at 500 m spacing over the projected square against Natural Earth 10m land polygons. Predominantly ocean/land means at least 60% sampled ocean/land; values between those thresholds are mixed.
- Corners in WGS84 (SW, SE, NE, NW):
  - SW: `80.31949862, 13.42343106`
  - SE: `80.78135823, 13.42425463`
  - NE: `80.78094149, 13.87636401`
  - NW: `80.31820167, 13.87551165`

## Coastline source and limits

- Coastline/land source: [Natural Earth 1:10m coastline](https://naciscdn.org/naturalearth/10m/physical/ne_10m_coastline.zip) and [land polygons](https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip); `ne_10m_coastline` 5.0.0-pre9 (archive VERSION.txt) and `ne_10m_land` v5.1.1.
- Coast distances are projected straight-line distances from the ROI centre to the nearest Natural Earth coastline segment. Land/ocean proportions are approximate area shares from 500 m regular sampling. Both use generalized 1:10m-scale data and are screening estimates, not a current high-resolution shoreline survey.
- The SAFE preview image was not used to place or calculate any ROI.

## Files

- `roi_candidates.geojson` — three WGS84 Polygon features with candidate metadata.
- `roi_candidates_preview.png` — annotated vector map with all candidates, coastline, land shading and longitude/latitude grid.
- `roi_candidates_report.md` — coordinate, dimension, validity, coastline and surface comparison.
