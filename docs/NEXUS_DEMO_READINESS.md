# NEXUS 2026 demo readiness

This guide separates capabilities implemented in the repository from claims that require external evidence.

## Recommended 7-minute demonstration

1. Start the backend with the intended SQLite database and evidence directory. The default AIS fixtures are generated and synthetic; run the LIVE demo seeder after startup, then start or refresh the frontend.
2. From backend/, run `python scripts/seed_synthetic_demo.py --base-url http://127.0.0.1:8000`. Open LIVE mode and confirm the backend status panel shows the generated synthetic AIS source, provenance, eight loaded AIS records, and declared fixture envelope.
3. Show the SAR candidate map and table. Explain that detections are candidates, not confirmed vessels.
4. Filter by VV and VH, then use Scene Provenance to distinguish REAL, SYNTHETIC, and UNKNOWN satellite batches. Open the Extensions section to explain the five replaceable workstreams and their current implementation status.
5. Select a candidate and show its evidence, AIS status, match explanation, nearest MMSI/distance/time when available, and review-priority explanation.
6. Explain how developers can add satellite providers, preprocessors, detectors, AIS providers, and review strategies through the documented interfaces.
7. Close with the proposed service model: deployment, integration, hosting, custom analytics, training, and support are service opportunities, not current revenue or deployed managed services.

## Truthful capability matrix

| Claim | Repository evidence | Safe presentation wording |
|---|---|---|
| Sentinel-1 preprocessing and CFAR candidate detection | person1_satellite_app pipeline, scripts, and tests | Candidate-generation workflow implemented; real-scene accuracy is not benchmarked |
| VV/VH polarization | Candidate reports and backend fields | VV and VH candidate records are supported |
| AIS loading and matching | Backend AIS loader, matcher, coverage logic, API and tests | CSV-based, coverage-aware AIS matching is implemented and tested |
| Live AIS provider | No provider configured; checked-in rows are synthetic | External AIS provider integration is an extension point / next step |
| Plugin architecture | Typed interfaces, registry, conformance checks, example peak detector | Plugin contracts and discovery are implemented; example detector is not a maritime model |
| Analyst dashboard | React/Leaflet map, filters, evidence and detail panels, LIVE/DEMO modes | Dashboard and backend API integration are implemented |
| Open-source release | Private repository; no root licence selected | Open-source-oriented architecture; publication and licence approval remain owner decisions |
| Production service | No API auth/rate limiting/production storage controls | Deployment and managed services are a proposed delivery model, not a production service today |
| Real scene performance | No labelled benchmark; original SAFE not available in the audited workspace | Candidate outputs have been generated and inspected; precision/recall and source authenticity are not established |

## Important safeguards

- Do not describe a SAR candidate as a confirmed ship.
- Do not call UNMATCHED_CANDIDATE a confirmed dark vessel.
- AIS_DATA_UNAVAILABLE means there is insufficient usable AIS data or applicable declared coverage to classify the match.
- The demo AIS CSV and coverage JSON are generated, explicitly synthetic fixtures; the LIVE candidate/evidence seeder also generates test-only records.
- The six-scene two-band SAR-style dataset generator produces artificial pixels and geometric labels for pipeline smoke tests only; it is not Sentinel-1, LS-SSDD, or a model-evaluation dataset.
- Declared AIS data coverage describes the stated data envelope; it does not guarantee radio reception.
- The review-priority score is a heuristic, not a probability of illegal activity.
- No project licence has been selected. Do not describe the repository as a public open-source release until the owner approves a licence and release review.
- The repository is currently private. Do not promise public community contributions before a public release.

## Suggested answers to likely jury questions

**What is open source about it?** The architecture is designed for extension through documented interfaces. The repository includes contributor guidance and plugin contracts for satellite providers, preprocessors, detectors, AIS providers, and review strategies. A licence and public release still require owner approval.

**How does AIS cross-check work?** The backend loads timestamped AIS CSV records and declared coverage metadata, evaluates nearby records in a configurable time and distance window, and can interpolate a same-MMSI track only when bracketing observations pass speed/course consistency checks. This implementation is tested with synthetic fixtures; no real provider is configured.

**How does it earn revenue?** The proposed service model is deployment, managed hosting, data-provider integration, custom detection/analytics, training, and support. These are proposed business services, not current paid contracts.

**What is demonstrated today?** The satellite candidate pipeline, VV/VH records, geospatial screening, backend persistence/API, evidence access, dashboard, AIS CSV loading/matching logic, and plugin interfaces. AIS examples are synthetic, and real-world vessel accuracy remains unmeasured.

## Pre-demo checklist

- [ ] Confirm the backend points to the intended database and evidence directory.
- [ ] Confirm the frontend API URL points to that backend.
- [ ] Run the LIVE synthetic seeder against the intended fresh/demo database; confirm all ten candidates and the `SYNTHETIC` provenance.
- [ ] Use LIVE mode for the integrated generated dataset; DEMO mode is also explicitly synthetic.
- [ ] Confirm total count and VV/VH counts before presenting.
- [ ] Confirm AIS source provenance and coverage status before quoting AIS match counts.
- [ ] Test map tile connectivity; keep the table/evidence as fallback if tiles fail.
- [ ] Keep a static screenshot/export of the candidate overlay as an offline fallback.
- [ ] Do not expose the unauthenticated development API to a public network.

## Release readiness

The repository is private and has no selected root licence. Before public release, the owner must select the licence, review third-party assets and optional model dependencies, decide data-access and security requirements, and complete a release review.