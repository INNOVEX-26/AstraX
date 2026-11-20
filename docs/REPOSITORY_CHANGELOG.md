# Repository changelog

This changelog records the integration work on `codex/astraX-completion`. It does not describe a merge into `main` or a push to GitHub.

## Integrated workstream history

- `34bc1a0` — ordinary merge of the backend workstream (`backend` head `49f3562`).
- `93b6071` — ordinary merge of the frontend workstream (`person3-frontend` head `f0e2e74`).
- Audit-hardening head `ea4c861` was preserved; its ROI/SNAP work was already represented in the fetched main line used for this integration branch. Person 1's existing satellite package was retained.

## AstraX implementation milestones

- `fdffe53` — complete API v1 validation, database migration, AIS/review logic, detection reads and summary, evidence upload/retrieval, and synthetic integration tests. Also removes the previously tracked root dependency tree and malformed frontend environment filename from the Git index.
- `f5b233b` — derive local UTM from scene location; preserve VV/VH measurements and association records; add standard plugin protocols, registry, example detector, and conformance tests.
- `98f4bf7` — wire the existing dashboard to live backend endpoints; keep demo/live data separate; add API, map, and App tests; remove redundant root Node manifests and use Leaflet directly.
- `23363a3` — make the documented backend `.env` workflow executable, pin `python-dotenv`, and add explicit local evidence/batch limits to the example settings.
- The final documentation and CI workflow commit is the delivery branch tip; its hash is stated with the implementation report delivery.

## Repository hygiene and documentation

The tracked root `node_modules` dependency files, redundant root npm manifests, malformed `frontend/.,env`, and unreferenced hero image were removed from the Git index/repository. The local installed dependency folders and unreferenced local hero file were preserved and ignored. Added `frontend/.env.example`; no real `.env`, database, evidence file, SAFE product, GeoTIFF, or model checkpoint is included.

The API, developer setup, architecture, plugin contracts, testing strategy, licensing proposal, security guide, and implementation limitations are documented under `docs/` and in the root contribution files. See [FINAL_IMPLEMENTATION_REPORT.md](FINAL_IMPLEMENTATION_REPORT.md) and [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md) for detailed results.
