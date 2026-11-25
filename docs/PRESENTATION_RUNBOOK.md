# GarudaNetra presentation runbook

This runbook is for a local, presentation-focused demonstration. It distinguishes the synthetic walkthrough from records loaded through the local backend.

## Before presenting

1. Start the local backend and frontend using the repository's [README startup instructions](../README.md#start-the-application-locally).
2. Confirm that the frontend opens and the dashboard renders.
3. Decide which mode you will demonstrate:
   - **Demo Mode** is deterministic and does not call the backend. All five records are synthetic teaching fixtures.
   - **Live Mode** loads records from the configured local backend. Check the backend status, record count, scene provenance and AIS source before presenting.
4. Confirm that the backend database and evidence directory contain the intended generated demonstration data. The default AIS source should be `GENERATED SYNTHETIC DEMO AIS` with eight rows loaded.
5. Test the map with the venue's network. If external OpenStreetMap tiles cannot load, the application keeps candidate markers visible over an offline coordinate grid. That grid is not a geographic basemap.
6. Select one record and test **Download Case Brief**. The action downloads a JSON file to the browser's normal download location.
7. In Demo Mode, inspect both synthetic scene-context cards. Test **Download CSV** and **Download GeoJSON** after applying a filter; both exports use the current filtered candidate set.
8. For a populated LIVE walkthrough, run `python scripts/seed_synthetic_demo.py --base-url http://127.0.0.1:8000` from the `backend/` directory after starting the API. Refresh LIVE mode and verify the `SYNTHETIC` provenance before demonstrating.

## Populated LIVE demonstration data

The repeatable seeder creates three scene batches with ten candidate records, ten generated PNG evidence previews, and uses the existing evidence and bulk-ingestion endpoints. The checked-in AIS fixture contains eight synthetic AIS observations and a matching declared data envelope. Expected examples include AIS Matched, Unmatched Candidate, and AIS Data Unavailable. These are controlled test cases, not observations of real traffic. The fixed batch IDs make the seed operation retry-safe for the same database; use a fresh database to reset the demonstration.

## Five-step guided walkthrough

In Demo Mode, use **Start guided walkthrough**. The panel moves through five steps and provides a short presenter cue for each:

1. **Satellite observation** — explain scene provenance and the difference between candidate generation and vessel identification.
2. **Geographic overview** — show the candidate markers and their table records.
3. **AIS context** — distinguish AIS Matched, Unmatched Candidate and AIS Data Unavailable.
4. **Analyst review** — the walkthrough selects SYNTH-SHIP-004 and opens its detector metadata, coastal context, AIS explanation, score factors and illustrative evidence.
5. **Case hand-off** — download the selected record's analyst case brief as JSON.

The highlighted candidate is selected automatically at step four. The case brief is a client-side export of the currently selected record; it does not write a review decision back to the backend.

## Filtered candidate exports

The dashboard provides two exports for the currently filtered records:

- **CSV** contains every filtered record, including records with missing or invalid coordinates. It retains scene provenance, AIS state, acquisition time, detector confidence and review-priority score.
- **GeoJSON** contains only records with valid latitude/longitude values and writes coordinates in GeoJSON order: longitude, latitude. Its metadata reports how many filtered records were omitted because coordinates were invalid or unavailable.

In Demo Mode, the exports identify the mode as DEMO and preserve the SYNTHETIC scene/AIS provenance. These are demonstration fixtures, not operational detections. Exporting data does not save an analyst decision to the backend.

## Safe language for the demonstration

| What the dashboard shows | Safe wording |
|---|---|
| A SAR detection marker | "A vessel candidate generated from the SAR processing workflow." |
| AIS Matched | "A corresponding AIS record was found in the loaded dataset; this alone does not confirm identity." |
| Unmatched Candidate | "No corresponding AIS record was found within applicable declared data coverage and the matching window; this candidate needs review." |
| AIS Data Unavailable | "The available AIS data or declared coverage was insufficient to assess a match." |
| Review-priority score | "A heuristic to help order human review, not a probability of illegal activity." |
| Synthetic evidence preview | "An illustrative interface asset, not a Sentinel-1 scene crop." |
| Offline coordinate grid | "Candidate coordinates are still plotted, but the geographic basemap tiles are unavailable." |

## Important limitations to disclose

- The five Demo Mode records, ten generated LIVE records, generated scene previews, uploaded evidence PNGs, AIS rows and coverage metadata are synthetic.
- The UI does not claim that a SAR return is a confirmed ship.
- The repository currently has no configured live AIS provider. The LIVE seeder uses a synthetic AIS CSV and explicitly synthetic coverage metadata.
- An unmatched result is not proof of illegal activity, and AIS coverage metadata does not guarantee radio reception.
- The case brief export packages the selected record and its explanation; it is not an official incident finding.
- The local development API is unauthenticated. Do not expose it to an untrusted network.

## Recovery during the presentation

- **Backend unavailable:** switch to Demo Mode and use the deterministic guided walkthrough. Do not describe those records as live.
- **Basemap unavailable:** use the offline coordinate grid and table. Explain that the grid is a coordinate fallback, not a geographic chart.
- **Evidence image unavailable:** show the evidence ID and metadata, and explain that the source evidence is not available in this session. Do not substitute the synthetic illustration for real source evidence.
- **No candidate selected:** click a table row or map marker. The details panel will expose the case brief download action.
