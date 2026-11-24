import { describe, expect, it } from 'vitest'
import { buildCaseBrief } from './caseBrief'

const candidate = {
  detection_id: 'SYNTH-SHIP-004',
  scene_id: 'DEMO-SCENE-004',
  scene_data_provenance: 'SYNTHETIC',
  latitude: 13.18,
  longitude: 80.46,
  confidence: 0.95,
  ais_status: 'UNMATCHED_CANDIDATE',
  ais_data_provenance: 'SYNTHETIC',
  review_state: 'PENDING_REVIEW',
  candidate_review_priority_score: 79,
  candidate_review_priority: 'HIGH',
  candidate_review_reasons: ['No corresponding AIS record in the sample coverage window'],
  candidate_review_breakdown: { factors: { ais_mismatch: 35, detector_confidence: 24 } },
}

describe('buildCaseBrief', () => {
  it('retains provenance, AIS interpretation, and review disclaimers', () => {
    const brief = buildCaseBrief(candidate, 'DEMO', '2026-11-24T12:00:00.000Z')

    expect(brief.source_mode).toBe('DEMO')
    expect(brief.data_warning).toMatch(/SYNTHETIC DEMO DATA/)
    expect(brief.candidate.scene_data_provenance).toBe('SYNTHETIC')
    expect(brief.candidate.ais.interpretation).toMatch(/candidate for human review/)
    expect(brief.candidate.analyst_review.priority_score).toBe(79)
    expect(brief.candidate.analyst_review.score_interpretation).toMatch(/not a probability/)
    expect(brief.generated_at_utc).toBe('2026-11-24T12:00:00.000Z')
  })

  it('does not describe unavailable AIS as an unmatched result', () => {
    const brief = buildCaseBrief({ ...candidate, ais_status: 'AIS_DATA_UNAVAILABLE' }, 'LIVE')

    expect(brief.candidate.ais.interpretation).toMatch(/insufficient applicable AIS data/)
    expect(brief.candidate.ais.interpretation).not.toMatch(/No corresponding AIS record was found/)
  })

  it('does not mix the candidate-review explanation with the backend risk explanation', () => {
    const brief = buildCaseBrief({
      ...candidate,
      candidate_review_priority_score: 72,
      candidate_review_reasons: [],
      candidate_review_breakdown: null,
      risk_reasons: ['Legacy backend risk explanation'],
      risk_breakdown: { factors: { ais_mismatch: 35 } },
    }, 'LIVE')

    expect(brief.candidate.analyst_review.priority_score).toBe(72)
    expect(brief.candidate.analyst_review.reasons).toEqual([])
    expect(brief.candidate.analyst_review.breakdown).toBeNull()
  })

  it('rejects an empty or unidentified candidate', () => {
    expect(() => buildCaseBrief(null)).toThrow(/selected detection is required/)
    expect(() => buildCaseBrief({})).toThrow(/selected detection is required/)
  })
})
