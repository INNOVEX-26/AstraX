const GUIDED_DEMO_STEPS = [
  {
    title: 'Start with the satellite observation',
    targetSection: 'dashboard',
    description: 'Begin with the selected scene and its provenance. Explain that the detector produces candidate locations from SAR data; it does not identify a vessel by itself.',
    presenterCue: 'The data shown in this walkthrough is explicitly synthetic. In LIVE mode, provenance is taken from the ingested batch.',
  },
  {
    title: 'Locate the candidate pattern',
    targetSection: 'map',
    description: 'Use the map to show where candidate records fall geographically. Select a marker or a table row to open its record.',
    presenterCue: 'A map marker is a geolocated candidate, not a confirmed ship track.',
  },
  {
    title: 'Cross-check the AIS context',
    targetSection: 'detections',
    description: 'Compare AIS Matched, Unmatched Candidate, and AIS Data Unavailable. These are different data states and must not be treated as interchangeable.',
    presenterCue: 'An unmatched candidate is only meaningful when applicable AIS data and declared coverage are available. Coverage metadata does not guarantee radio reception.',
  },
  {
    title: 'Explain why a candidate needs review',
    targetSection: 'detections',
    description: 'Open the highlighted candidate and inspect the detector metadata, polarization, coastline classification, AIS explanation, and review-priority factors.',
    presenterCue: 'The review score is a prioritisation heuristic. It is not a probability of illegal activity or a vessel identity.',
  },
  {
    title: 'Create an analyst hand-off',
    targetSection: 'detections',
    description: 'Download the selected candidate as a structured case brief containing its provenance, coordinates, AIS context, review explanation, and evidence reference.',
    presenterCue: 'The brief preserves the source mode and the synthetic-data warning so the record is not mistaken for verified operational intelligence.',
  },
]

export default GUIDED_DEMO_STEPS
