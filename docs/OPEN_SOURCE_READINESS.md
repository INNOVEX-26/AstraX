# Open-source readiness

## Prepared

- Added a root project overview, contributor instructions, code of conduct, security reporting guide, developer setup, testing guide, architecture description, API v1 contract, machine-readable batch schema, detection schema, and plugin-development guide.
- Added typed replaceable interfaces and a runnable synthetic example detector with conformance checks. Python entry-point discovery is opt-in through installed package metadata; AstraX does not install plugins automatically.
- Removed tracked `node_modules`, the malformed frontend environment filename, and an unused image without a source/licence note. Local installed dependencies and the unreferenced local image file were preserved. Added `.env.example` and repository ignores.
- Reviewed current frontend dependency metadata and removed `react-leaflet` because its declared Hippocratic-2.1 terms did not fit a conventional open-source readiness goal. Direct Leaflet remains with tile attribution.
- Confirmed the checked-in AIS fixture is synthetic, the dataset manifest marks LS-SSDD as not downloaded, and no model checkpoint path is present.
- Added separate CI workflows for the satellite app, backend, frontend, and synthetic repository integration.

## Owner decisions still required

- Select and add the root project licence after confirming ownership and compatibility. [LICENSE_PROPOSAL.md](../LICENSE_PROPOSAL.md) compares MIT, Apache-2.0, and GPL-3.0-or-later; none is selected here.
- Decide whether the optional Ultralytics integration should be an AGPL-compatible contribution, an out-of-tree plugin, replaced, or used under another valid agreement. The upstream describes AGPL-3.0 licensing for its open-source code and trained models.
- Review the preliminary third-party inventory and approve any release notices. Do not make the GitHub repository public as part of this work.
- Define production authentication, evidence access, retention, and incident response before network deployment.

## Verification status

The local test and build outcomes are in [FINAL_TEST_REPORT.md](FINAL_TEST_REPORT.md). GitHub Actions workflow files were added but a successful remote run is not claimed. See [REMAINING_LIMITATIONS.md](REMAINING_LIMITATIONS.md) for data, SNAP, benchmark, and operational gaps.
