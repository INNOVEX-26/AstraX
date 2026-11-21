# Candidate B CFAR experiment

This is a controlled, one-factor-at-a-time study of the existing two-dimensional CA-CFAR detector. It keeps the production baseline unchanged and writes every report under the timestamped real-validation run directory. No configuration was selected or promoted from candidate counts alone.

## Detector behavior

`CFARConfig` implements cell-averaging CFAR. It estimates local clutter power from a box-shaped training window around each cell, excludes the guard window, computes an analytical threshold for the requested PFA, and filters connected components by size and peak-to-local-background ratio. The mean estimator is sensitive to heterogeneous clutter and bright returns inside the training region. It is not OS-CFAR. The detector excludes image/tile borders where the training window is clipped; nodata pixels are omitted from local training means subject to `min_valid_training_fraction`.

The Candidate B raster has no declared nodata value and its GDAL mask marks all 25,010,001 pixels per band valid. Nodata handling is covered by synthetic tests, not by this real image. A robust order-statistic estimator or local-normalization detector remains a separate experiment; no alternate detector was promoted without independently labelled examples.

## Configurations

The baseline was guard radius 2, training radius 8, PFA `1e-5`, minimum component size 1, maximum 5,000, linear Sigma0 input, peak/background minimum 3, tile size 1,024 and overlap 128. The preserved minimum-three-pixel run changes only minimum component size to 3. Ten one-factor studies additionally changed minimum size (5, 8), PFA (`1e-4`, `1e-6`), guard/training radii (3/12, 4/16), peak/background minimum (2.5, 4), maximum component size (100), or overlap (0). All 12 configurations ran on both VV and VH: 24 reports total.

| Configuration | VV candidates | VH candidates |
|---|---:|---:|
| Baseline, min pixels 1 | 1,925 | 1,834 |
| Minimum 3 pixels | 398 | 1,200 |
| Minimum 5 pixels | 194 | 778 |
| Minimum 8 pixels | 83 | 405 |
| PFA `1e-4` | 8,205 | 2,470 |
| PFA `1e-6` | 659 | 1,414 |
| Guard 3 / training 12 | 1,361 | 1,899 |
| Guard 4 / training 16 | 1,279 | 1,956 |
| Peak/background minimum 2.5 | 1,925 | 1,834 |
| Peak/background minimum 4 | 1,925 | 1,834 |
| Maximum component 100 | 1,925 | 1,834 |
| Tile overlap 0 | 1,898 | 1,814 |

Counts are screening diagnostics only. The minimum 3/5/8 settings remove small components by construction. PFA `1e-4` increases output volume, while `1e-6` reduces it. The peak/background and maximum-size sweeps did not change these candidate counts because other thresholds or this scene's component-size distribution dominated. None of these observations measure precision.

## Edge and clutter checks

The baseline and zero-overlap reports were compared by candidate center. Within a two-pixel radius, 1,898 of 1,925 baseline VV candidates and 1,815 of 1,834 baseline VH candidates had a nearby zero-overlap candidate; 27 VV and 19 VH baseline centers had no counterpart within 2 pixels. The zero-overlap run had 27 fewer VV and 20 fewer VH candidates overall. Candidate centers near tile-window boundaries were also counted. These are tile-sensitivity measurements, not labels for false or missed targets.

At baseline, component pixel counts ranged from 1 to 16 in VV (median 1) and 1 to 17 in VH (median 4). Peak/background median values were 13.21 VV and 19.41 VH. High ratios describe contrast against the local CA estimate, not vessel confidence. Strong clutter can also produce high values.

## Reproduce

From `person1_satellite_app` using its configured environment:

```powershell
python scripts\run_cfar_experiments.py `
  --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif `
  --output-dir outputs\real_validation\<new-timestamp>\cfar_study

python scripts\analyze_cfar_edge_effects.py `
  --raster outputs\roi_products\candidate_B\Candidate_B_verified_BigTIFF_VV_VH.tif `
  --cfar-dir outputs\real_validation\<same-timestamp>\cfar_study `
  --output outputs\real_validation\<same-timestamp>\cfar_edge_analysis.json
```

The comparison JSON records the raster SHA-256, full configurations, bands, tile settings, component-size distributions, peak/background/peak/background-level distributions, runtime, warnings, valid/nodata counts, and report paths. Candidate B's study is at `outputs/real_validation/garudanetra_final_20261121_070548/cfar_study/cfar_experiment_comparison.json`; edge results are in the adjacent `cfar_edge_analysis.json`.

## Limits

No ground-truth inventory exists for this scene. A lower candidate count is not evidence of better precision or accuracy, and no new settings were selected as production defaults. CA-CFAR, component filtering, coastline screening, VV/VH spatial association, and heuristic review priority remain candidate-generation and triage tools. Future CA-vs-OS-CFAR or fusion studies need a frozen labelled sample and an exhaustive enough scene reference to measure missed targets.
