export const GUIDED_DEMO_STEPS = [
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

export default function GuidedDemoPanel({
  stepIndex,
  onStart,
  onStepChange,
  onEnd,
}) {
  const active = Number.isInteger(stepIndex)
  const step = active ? GUIDED_DEMO_STEPS[stepIndex] : null

  return (
    <section className="guided-demo-panel" id="guided-demo" aria-label="Guided presentation walkthrough">
      {!active ? (
        <div className="guided-demo-intro">
          <div className="guided-demo-copy">
            <span className="guided-eyebrow">PRESENTATION WALKTHROUGH · 5 STEPS</span>
            <h2>Take the jury through a maritime investigation</h2>
            <p>
              A short, interactive route through the observation, map, AIS context,
              analyst review, and case hand-off. This walkthrough starts in synthetic Demo Mode.
            </p>
          </div>
          <button className="guided-primary-button" type="button" onClick={onStart}>
            Start guided walkthrough
          </button>
        </div>
      ) : (
        <>
          <div className="guided-progress" role="progressbar" aria-label="Walkthrough progress" aria-valuemin="1" aria-valuemax={GUIDED_DEMO_STEPS.length} aria-valuenow={stepIndex + 1}>
            {GUIDED_DEMO_STEPS.map((item, index) => (
              <span
                key={item.title}
                className={index <= stepIndex ? 'guided-progress-segment complete' : 'guided-progress-segment'}
              />
            ))}
          </div>
          <div className="guided-demo-body">
            <div className="guided-step-count">STEP {String(stepIndex + 1).padStart(2, '0')} / {String(GUIDED_DEMO_STEPS.length).padStart(2, '0')}</div>
            <h2>{step.title}</h2>
            <p>{step.description}</p>
            <p className="guided-presenter-cue"><strong>Presenter cue</strong>{step.presenterCue}</p>
          </div>
          <div className="guided-demo-actions">
            <button type="button" className="guided-secondary-button" onClick={() => onStepChange(stepIndex - 1)} disabled={stepIndex === 0}>
              Back
            </button>
            <div className="guided-step-dots" aria-label={`Step ${stepIndex + 1} of ${GUIDED_DEMO_STEPS.length}`}>
              {GUIDED_DEMO_STEPS.map((item, index) => (
                <span key={item.title} className={index === stepIndex ? 'active' : ''} />
              ))}
            </div>
            {stepIndex < GUIDED_DEMO_STEPS.length - 1 ? (
              <button type="button" className="guided-primary-button" onClick={() => onStepChange(stepIndex + 1)}>
                Next step
              </button>
            ) : (
              <button type="button" className="guided-primary-button" onClick={onEnd}>
                Finish walkthrough
              </button>
            )}
            <button type="button" className="guided-text-button" onClick={onEnd}>End</button>
          </div>
        </>
      )}
    </section>
  )
}
