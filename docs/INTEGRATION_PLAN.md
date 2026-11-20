# Integration plan and completed sequence

This plan preserved the three existing workstreams and integrates them on `codex/astraX-completion`.

1. **Audit and preserve** — check status/history, fetch without reset, create backup branch refs, record local outputs, and test the satellite package independently.
2. **Stable API v1** — accept `UNKNOWN` provenance and unknown acquisition times, standardize scene/detector/detection fields, and calculate AIS/review fields only in the backend.
3. **Backend reads and safety** — add detection filters/detail, summary metrics, coverage-aware AIS explanations, authoritative review-priority components, and non-destructive SQLite migrations.
4. **Evidence workflow** — upload PNG crops using generated IDs before batch submission; preserve local retry payloads and use idempotent upload/batch semantics.
5. **Frontend** — retain the existing dashboard and demo data, use actual v1 routes in LIVE, and test empty/error/loading/filter paths.
6. **Satellite extensibility** — retain existing SNAP/ROI/CFAR work; add common typed plugin contracts, example detector, VV/VH candidate associations, and synthetic end-to-end coverage.
7. **Community/CI preparation** — document architecture and API, add setup/contribution/security/licence proposal documents, add per-workstream workflows, run local checks, and report remaining limits.

The work follows the sequence above. SNAP and Copernicus integrations remain dependent on source data, installed SNAP, and user credentials. Their testable contract and reporting paths are retained without claiming a real-scene run.
