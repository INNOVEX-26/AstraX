# Third-party code, imagery, and model inventory

This is a development inventory, not a legal opinion or a complete generated NOTICE file. Recheck package metadata and source licences before a release.

## Reviewed in this integration branch

- The frontend lockfile currently has no dependency declaring `Hippocratic-2.1` and no package without a licence field. React and React DOM declare MIT; Leaflet declares BSD-2-Clause. Transitive build dependencies include MPL-2.0 and CC-BY-4.0 entries, so redistributable builds should retain their required notices/attribution.
- `react-leaflet` 5 declared Hippocratic-2.1 in its package metadata and upstream repository. The dependency has been removed; the existing map now uses Leaflet directly, retaining OSM attribution. See [upstream licence](https://github.com/PaulLeCam/react-leaflet/blob/master/LICENSE.md).
- Backend direct dependencies declare permissive licences in their package metadata (FastAPI/Pydantic/SQLAlchemy MIT; Uvicorn/httpx BSD-family; [python-dotenv BSD-3-Clause metadata](https://pypi.org/project/python-dotenv/); python-multipart Apache-2.0). Satellite core dependencies include NumPy/Rasterio BSD-family, pyproj MIT, and Pillow HPND. Verify exact bundled notices for a release build.
- The optional `yolo` extra names Ultralytics. Ultralytics states its code and trained models are offered under AGPL-3.0 for open-source use, with separate commercial licensing available. Do not bundle or deploy it under an MIT/Apache AstraX distribution without an explicit compatibility review and owner decision. The integration contains no checkpoint and generic COCO weights are not treated as SAR evidence. See [Ultralytics licence guidance](https://www.ultralytics.com/license) and [AGPL terms](https://www.ultralytics.com/legal/agpl-3-0-software-license).
- The checked-in synthetic AIS CSV and coverage file are labelled synthetic. The Person 1 asset manifest says the LS-SSDD dataset is not downloaded and the SAR checkpoint is unverified with no path or licence. No model weights are included.
- The tracked Sentinel-1D ROI candidate preview is a generated chart, not a SAFE image. Its caption credits Natural Earth coastline/land data; Natural Earth states the published data is public domain in its [terms of use](https://www.naturalearthdata.com/about/terms-of-use/). The source SAFE product is absent from this workspace, so its scene-derived coordinates are not independently reproducible here.
- `frontend/src/assets/hero.png` had no source/licence note and no code references; it was removed from the Git index while its local file was preserved. Other repository assets should still be checked before a public release.

## Release gate

The root AstraX licence is intentionally not selected. Before public release, the repository owner should choose the project licence, decide whether the optional Ultralytics integration is compatible or needs isolation/removal, record exact package versions and notices, and confirm rights for every non-code image/dataset/model. No repository visibility change has been made.
