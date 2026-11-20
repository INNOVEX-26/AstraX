# Package 4 — Candidate Review and Visualization

## Features
- Transparent heuristic review-priority score and tier.
- Sorts candidate detections by review score.
- Emits component scores and limitations in JSON.
- Creates an image overlay with candidate bounding boxes and labels.
- Creates stretched PNG evidence crops for each candidate.

## Commands

```powershell
python -m person1_app review --input outputs/detections/detections.json --output outputs/review/review_report.json
python -m person1_app overlay --raster data/satellite/processed/sentinel1_sigma0.tif --detections outputs/detections/detections.json --output outputs/review/detection_overlay.png --crops-dir outputs/review/crops
```

## Interpretation safeguards
- This score is a review-priority heuristic, not a trained vessel classifier.
- CFAR/YOLO boxes are algorithmic candidates, not confirmed ships.
- A candidate does not establish identity, illegality, or AIS mismatch.
- Human review against the source imagery remains required.
- Review scoring uses detector confidence, peak-to-background ratio when present, a weak bounding-box compactness prior, and a weak size prior. Components are exposed in output for transparency.

## Test status
Package 4 test suite: 3 tests covering score transparency, report ordering/summary, and overlay/crop creation. Full suite at package build: 39 passed.
