const AIS_INTERPRETATIONS = {
  AIS_MATCHED: 'A corresponding AIS record was found in the loaded dataset. This does not independently confirm vessel identity.',
  UNMATCHED_CANDIDATE: 'No corresponding AIS record was found within the applicable declared data coverage and matching window. This remains a candidate for human review; AIS data may be incomplete.',
  AIS_DATA_UNAVAILABLE: 'There was insufficient applicable AIS data or declared coverage to assess a match. This state must not be interpreted as an AIS mismatch.',
}

const firstAvailable = (...values) => values.find((value) => value !== undefined && value !== null)

export function buildCaseBrief(candidate, dataMode = 'DEMO', generatedAt = new Date().toISOString()) {
  if (!candidate || !candidate.detection_id) {
    throw new TypeError('A selected detection is required to create a case brief.')
  }

  const hasCandidateReviewScore = candidate.candidate_review_priority_score !== undefined
    && candidate.candidate_review_priority_score !== null
  const reviewScore = hasCandidateReviewScore
    ? candidate.candidate_review_priority_score
    : firstAvailable(candidate.review_priority_score, candidate.risk_score)
  const reviewReasons = hasCandidateReviewScore
    ? candidate.candidate_review_reasons ?? []
    : firstAvailable(candidate.risk_reasons, [])
  const reviewBreakdown = hasCandidateReviewScore
    ? candidate.candidate_review_breakdown ?? null
    : firstAvailable(candidate.review_priority_breakdown, candidate.risk_breakdown)

  return {
    schema_version: '1.0',
    report_type: 'GarudaNetra analyst case brief',
    generated_at_utc: generatedAt,
    source_mode: dataMode,
    data_warning: dataMode === 'DEMO'
      ? 'SYNTHETIC DEMO DATA — NOT LIVE VESSEL TRACKING OR VERIFIED OPERATIONAL INTELLIGENCE.'
      : 'Backend record exported by the analyst. Verify source provenance and AIS availability before operational use.',
    candidate: {
      detection_id: candidate.detection_id,
      source_detection_id: candidate.source_detection_id ?? null,
      scene_id: candidate.scene_id ?? null,
      scene_data_provenance: candidate.scene_data_provenance ?? 'UNKNOWN',
      acquisition_time_utc: candidate.acquisition_time_utc ?? null,
      latitude: candidate.latitude ?? null,
      longitude: candidate.longitude ?? null,
      detector: candidate.detector ?? null,
      detector_version: candidate.detector_version ?? null,
      detector_model_name: candidate.detector_model_name ?? null,
      polarization: candidate.polarization ?? null,
      coastal_classification: candidate.coastal_classification ?? null,
      shoreline_distance_m: candidate.shoreline_distance_m ?? null,
      confidence: candidate.confidence ?? null,
      estimated_length_m: candidate.estimated_length_m ?? null,
      evidence_id: candidate.evidence_id ?? null,
      ais: {
        status: candidate.ais_status ?? 'NOT_AVAILABLE',
        interpretation: AIS_INTERPRETATIONS[candidate.ais_status] ?? 'AIS status is not available; no match conclusion should be inferred.',
        source: candidate.ais_source ?? null,
        data_provenance: candidate.ais_data_provenance ?? null,
        status_reason: candidate.ais_status_reason ?? null,
        nearest_mmsi: candidate.nearest_ais_mmsi ?? null,
        nearest_distance_km: candidate.nearest_ais_distance_km ?? null,
        nearest_timestamp_utc: candidate.nearest_ais_timestamp_utc ?? null,
        candidate_count: candidate.ais_candidate_count ?? null,
      },
      analyst_review: {
        state: candidate.review_state ?? 'PENDING_REVIEW',
        priority: candidate.candidate_review_priority ?? candidate.review_label ?? null,
        priority_score: reviewScore ?? null,
        score_interpretation: 'Review-priority heuristic for organising human review; not a probability of illegal activity.',
        reasons: Array.isArray(reviewReasons) ? reviewReasons : [String(reviewReasons)],
        breakdown: reviewBreakdown ?? null,
      },
    },
  }
}

export function downloadCaseBrief(candidate, dataMode = 'DEMO') {
  const brief = buildCaseBrief(candidate, dataMode)
  const safeId = String(candidate.detection_id).replace(/[^a-z0-9_-]/gi, '_')
  const fileName = `garudanetra-case-${safeId}.json`
  const blob = new Blob([JSON.stringify(brief, null, 2)], { type: 'application/json' })
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = fileName
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
  return fileName
}
