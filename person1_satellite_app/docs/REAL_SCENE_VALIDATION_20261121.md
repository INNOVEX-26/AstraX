# Candidate B real-scene validation (2026-11-21)

## Provenance and processing

Input SAFE: `S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573.zip`; acquisition time from product ID: 2026-10-28 00:31:08 UTC. Its SHA-256 is `6d1de9412418a0c141a4f6198e3652ebe6ed6d3b2206da92a22b6d366aba7f6b`.

The recorded SNAP receipt has return code 0 and completion state `COMPLETED`. The native SNAP raster and lossless BigTIFF derivative are both 5,001 × 5,001, two Float32 bands, EPSG:32644, 10 m pixels, nodata unset. SNAP processing reported 161.656 seconds. A full blockwise comparison checked all 25,010,001 valid samples in each band, matching masks and values exactly, with zero differing pixels and maximum absolute difference 0. Band 1 is Sigma0_VV; Band 2 is Sigma0_VH. The required raster metadata (dimensions, count, CRS, affine transform, types and nodata) match. The descriptive band metadata differs: the native TIFF descriptions are unset while the derivative labels them `Sigma0_VV` and `Sigma0_VH`. The original SAFE, native raster, and BigTIFF were not modified.

| Raster | SHA-256 |
|---|---|
| Native SNAP TIFF | `7034f25a9aea6461ce9c54f0c75ab017d9af495628092a00585d590e528187cb` |
| Verified BigTIFF derivative | `0983441ad95b858ebdd2410481e7d3fc8257359eee526b032c48000681a5a679` |

The SAFE product verifies source provenance, not ship identity or algorithm accuracy.

## GSHHG validation

GSHHG 2.3.7 high-resolution (`h`) Level 1 land polygons were used. The official 149,157,845-byte archive passed `ZipFile.testzip()` CRC checking; PyShp read all 144,749 Level-1 feature geometries; `.shp`, `.shx`, `.dbf`, and `.prj` components are non-empty. Metadata records the official source, 2017 release attribution, and LGPL. The archive is retained in the ignored experiment output folder; extracted global data are under `person1_satellite_app/data/geospatial/gshhg/` and ignored by Git.

The implemented Python downloader failed TLS certificate verification in this environment. No verification bypass was used. The archive was retrieved from the same official HTTPS URL using `curl.exe` with certificate validation, passed the safe extraction utility (including CRC and path-traversal checks), then passed local CLI and full shapefile validation. No alternate coastline dataset was used.

## Land/shoreline screening

One 1,000 m buffer mask was generated and reused for VV and VH. The mask matches the source raster's dimensions, CRS, and affine transform. Its values were 0 OPEN_WATER: 19,379,574 pixels; 1 LAND: 5,014,234; 2 SHORELINE_ZONE: 616,193; 255 NODATA: 0 (the source raster has no nodata pixels). The mask visual and sample contact sheets are in `outputs/real_validation/garudanetra_final_20261121_070548/visual_qc/`.

| Source report | Original candidates | LAND | SHORELINE_ZONE | OPEN_WATER | UNCLASSIFIED | OUTSIDE_RASTER |
|---|---:|---:|---:|---:|---:|---:|
| VV min-3 | 398 | 265 | 27 | 106 | 0 | 0 |
| VH min-3 | 1,200 | 1,162 | 29 | 9 | 0 | 0 |

All input records occur exactly once in their output, original detection fields are unchanged, summaries match, and invalid-geometry warnings are zero. Every detection has a valid class; none were silently treated as open water. The mask and detection classifications use the same projected land geometry. The strong land concentration—especially for VH—is consistent with a geographic screen separating land returns from water returns; it does not make the open-water subset confirmed vessels.

The shoreline is a historical, approximate 2017 reference. It can be wrong around reclamation, erosion, small islands and new coastal works. The buffer is a geographic uncertainty zone, not a vessel exclusion rule.

## Detector, ranking and VV/VH association

The original minimum-three-pixel inputs contain 398 VV and 1,200 VH candidates, down from baseline 1,925 VV and 1,834 VH. The one-factor CFAR study and tile-edge comparison are reported in [CFAR experiments and limitations](CFAR_EXPERIMENTS_AND_LIMITATIONS.md). The minimum-pixel filter does not establish improved precision. The current review-priority distributions are VV HIGH/MEDIUM/LOW: 56/335/7; VH: 335/852/13. All remain `PENDING_REVIEW`.

At the configured 20 m association radius, the association report contains 105 VV/VH pairs: 97 with centers within 20 m and 8 whose footprints overlap without meeting that center-distance rule. At 50 m there are 120 pairs; at 100 m there are 154. These are spatial associations, not independent confirmation. None is labelled as such by the pipeline.

The contact sheets and overlays were visually inspected as imagery and mask QA only. There is no manual candidate truth label. The 111-record stratified annotation package has 0 labels. Precision, recall, F1, false-positive rate, false-negative rate and detection accuracy are not available.

## Backend and frontend

The isolated localhost backend accepted 398 VV and 1,200 VH candidates and 1,598 PNG evidence files. All records retained REAL satellite provenance, original source IDs, their respective VV/VH polarization and coast class, `PENDING_REVIEW`, and `cfar_confirmed=false`. Replaying each batch returned `idempotent_replay=true`; the backend still contained exactly 1,598 unique detections. AIS isolation was verified: 0 AIS records, no loaded coverage, no declared coverage, and all candidates `AIS_DATA_UNAVAILABLE`. The local server and database were isolated from the demo/production database and stopped after validation. No AIS correlation took place.

The frontend displays candidate polarization, coastal class, review state, detector, evidence and provenance and includes filters for polarization, shoreline class, review state, detector, scene, AIS state and review score. Candidate rows/details are labelled as pending unverified detections. Build/test results are recorded in the final command report, not inferred from old package reports.

## Detailed run artifacts

All generated reports are under `outputs/real_validation/garudanetra_final_20261121_070548/`. Key files include `raster_equivalence_report.json`, `gshhg_integrity_validation.json`, `screening_validation.json`, `land_shoreline_mask.tif`, screened and ranked VV/VH JSON, three VV/VH association JSON files, `cfar_study/cfar_experiment_comparison.json`, `cfar_edge_analysis.json`, `annotation_package_corrected/annotation_manifest.json`, `annotation_initial_evaluation.json`, and `backend_integration_final_20261121_0748/integration_validation.json`.

This is real-data processing and integration validation, not ground-truth validation. No detector default was changed based on these counts.

## Reproduce the raster audit and master report

Run these from `person1_satellite_app`, using a new `<run>` directory. The SAFE, native TIFF, BigTIFF, and original detection reports are read-only inputs. `verify_raster_equivalence.py` scans both bands blockwise and refuses to claim equivalence if required metadata, masks, or pixels differ.

```powershell
python scripts\verify_raster_equivalence.py `
  --native outputs\roi_products\candidate_B\S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573_Candidate_B_ROI_50km_10m_VV_VH.tif `
  --derivative outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif `
  --output outputs\real_validation\<run>\raster_equivalence_audit_final.json

python scripts\validate_gshhg_dataset.py `
  --archive outputs\real_validation\<run>\gshhg-shp-2.3.7.zip `
  --shapefile data\geospatial\gshhg\GSHHS_shp\h\GSHHS_h_L1.shp `
  --output outputs\real_validation\<run>\gshhg_integrity_validation.json

python scripts\build_experiment_report.py `
  --run-dir outputs\real_validation\<run> `
  --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif `
  --native-raster outputs\roi_products\candidate_B\S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573_Candidate_B_ROI_50km_10m_VV_VH.tif `
  --source-safe ..\data\satellite\raw\sentinel_scene\S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573.zip `
  --input-reports-dir outputs\real_validation\candidate_B_20261121_054115 `
  --roi-product-dir outputs\roi_products\candidate_B `
  --gshhg-shapefile data\geospatial\gshhg\GSHHS_shp\h\GSHHS_h_L1.shp `
  --backend-validation outputs\real_validation\<run>\backend_integration\integration_validation.json `
  --validation-summary outputs\real_validation\<run>\validation_summary.json `
  --output-json outputs\real_validation\<run>\master_experiment_report.json `
  --output-markdown outputs\real_validation\<run>\master_experiment_report.md
```

The report builder refuses to overwrite existing reports. For a fresh end-to-end run, create the screening, CFAR, association, annotation, backend, and test summary artifacts first as described in the linked coastline, CFAR, and analyst workflow documents.
