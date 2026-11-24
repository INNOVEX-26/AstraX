import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

const downloads = vi.hoisted(() => ({
  downloadDetectionsCsv: vi.fn(),
  downloadDetectionsGeoJson: vi.fn(),
}))

vi.mock('./utils/detectionExport', () => downloads)

const api = vi.hoisted(() => ({
  checkBackendHealth: vi.fn(),
  evidenceContentUrl: vi.fn((path) => `http://127.0.0.1:8000${path}`),
  syntheticScenePreviewUrl: vi.fn((sceneId) => `http://127.0.0.1:8000/api/v1/demo/scenes/${sceneId}/preview`),
  getAisStatus: vi.fn(),
  getDetectionById: vi.fn(),
  getDetections: vi.fn(),
  getSummary: vi.fn(),
}))

vi.mock('./services/api', () => api)
vi.mock('./components/MaritimeMap', () => ({
  default: ({ detections }) => <div aria-label="Interactive maritime detection map">{detections.length} mapped records</div>,
}))

const liveDetection = {
  detection_id: 'scene-1:DET-000001',
  scene_id: 'scene-1',
  acquisition_time_utc: null,
  latitude: 13.2,
  longitude: 80.4,
  confidence: 0.8,
  ais_status: 'AIS_DATA_UNAVAILABLE',
  scene_data_provenance: 'UNKNOWN',
  review_priority_score: 20,
  risk_score: 20,
}

beforeEach(() => {
  vi.clearAllMocks()
  api.checkBackendHealth.mockResolvedValue({ status: 'ok' })
  api.getDetections.mockResolvedValue([liveDetection])
  api.getSummary.mockResolvedValue({
    total_detections: 1,
    ais_matched_count: 0,
    unmatched_candidate_count: 0,
    ais_unavailable_count: 1,
    review_required_count: 0,
    average_detector_confidence: 0.8,
    average_review_priority_score: 20,
    pending_review_count: 1,
    average_candidate_review_priority_score: 74.5,
  })
  api.getAisStatus.mockResolvedValue({
    source_name: 'Synthetic test AIS',
    data_provenance: 'SYNTHETIC',
    coverage_declared: true,
    time_start_utc: '2026-11-22T04:00:00Z',
    time_end_utc: '2026-11-23T07:00:00Z',
    bbox: { min_latitude: 12.7, max_latitude: 13.65, min_longitude: 79.9, max_longitude: 81.1 },
  })
  api.getDetectionById.mockResolvedValue({ ...liveDetection, evidence: null })
})

describe('dashboard data modes', () => {
  it('keeps DEMO records clearly labelled when selected', async () => {
    render(<App />)
    await waitFor(() => expect(api.getDetections).toHaveBeenCalled())
    fireEvent.click(screen.getAllByRole('button', { name: 'Demo Mode' })[0])
    expect(screen.getByText('SYNTHETIC DEMO DATA — NOT LIVE VESSEL TRACKING')).toBeInTheDocument()
  })

  it('explains the modular extension points in the dashboard', () => {
    render(<App />)
    expect(screen.getByRole('heading', { name: 'Open Extension Architecture' })).toBeInTheDocument()
    expect(screen.getByText('CFAR + Plugin API')).toBeInTheDocument()
    expect(screen.getByText('CSV + Matcher')).toBeInTheDocument()
    expect(screen.getByText(/No live AIS provider is configured/)).toBeInTheDocument()
  })

  it('guides the presenter through candidate review and highlights the case to export', () => {
    render(<App />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Demo Mode' })[0])
    fireEvent.click(screen.getByRole('button', { name: 'Start guided walkthrough' }))

    expect(screen.getByText('STEP 01 / 05')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Next step' }))
    fireEvent.click(screen.getByRole('button', { name: 'Next step' }))
    fireEvent.click(screen.getByRole('button', { name: 'Next step' }))

    expect(screen.getByText('STEP 04 / 05')).toBeInTheDocument()
    expect(screen.getAllByText('SYNTH-SHIP-004').length).toBeGreaterThan(0)
    expect(screen.getByRole('heading', { name: 'Detection Details' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Download Case Brief' })).toBeInTheDocument()
    expect(screen.getByText('Review-priority factor breakdown')).toBeInTheDocument()
    expect(screen.getByText(/Synthetic SAR-style illustration/)).toBeInTheDocument()
  })

  it('shows synthetic scene context and exports the currently filtered demo records', () => {
    render(<App />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Demo Mode' })[0])

    expect(screen.getByRole('region', { name: 'Synthetic scene context' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'DEMO-S2-CHENNAI-002' })).toBeInTheDocument()
    expect(screen.getAllByText('SYNTH-SHIP-005').length).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }))
    expect(downloads.downloadDetectionsCsv).toHaveBeenCalledWith(
      expect.arrayContaining([expect.objectContaining({ detection_id: 'SYNTH-SHIP-005' })]),
      'DEMO',
    )

    fireEvent.click(screen.getByRole('button', { name: 'Download GeoJSON' }))
    expect(downloads.downloadDetectionsGeoJson).toHaveBeenCalledWith(
      expect.arrayContaining([expect.objectContaining({ detection_id: 'SYNTH-SHIP-005' })]),
      'DEMO',
    )
  })

  it('loads LIVE records from the backend and applies the selected filters there', async () => {
    render(<App />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Live Mode' })[0])
    await waitFor(() => expect(screen.getByText(/Backend connected successfully/)).toBeInTheDocument())
    expect(api.getDetections).toHaveBeenCalledWith({
      ais_status: undefined,
      limit: 5000,
    })
    expect(screen.getAllByText('scene-1:DET-000001').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Pending Human Review').length).toBeGreaterThan(0)
    expect(screen.getByText(/Declared AIS data envelope/)).toHaveTextContent('Latitude 12.7–13.65, longitude 79.9–81.1')

    fireEvent.change(screen.getByLabelText('AIS Status'), { target: { value: 'AIS_DATA_UNAVAILABLE' } })
    await waitFor(() => expect(api.getDetections).toHaveBeenLastCalledWith({
      ais_status: 'AIS_DATA_UNAVAILABLE',
      limit: 5000,
    }))
  })

  it('discloses synthetic LIVE data and shows backend scene previews', async () => {
    api.getDetections.mockResolvedValue([{
      ...liveDetection,
      scene_id: 'GN-SYNTH-CHENNAI-20261122-A',
      scene_data_provenance: 'SYNTHETIC',
    }])
    api.getSummary.mockResolvedValue({
      total_detections: 1,
      ais_matched_count: 0,
      unmatched_candidate_count: 0,
      ais_unavailable_count: 1,
      pending_review_count: 1,
      observations_by_provenance: { SYNTHETIC: 1 },
    })
    render(<App />)
    await waitFor(() => expect(screen.getByRole('region', { name: 'Synthetic scene previews' })).toBeInTheDocument())
    expect(screen.getByRole('status')).toHaveTextContent(/SYNTHETIC DEMONSTRATION DATA ACTIVE/)
    expect(screen.getByAltText(/Generated synthetic overview/)).toHaveAttribute(
      'src',
      'http://127.0.0.1:8000/api/v1/demo/scenes/GN-SYNTH-CHENNAI-20261122-A/preview',
    )
  })

  it('exports only the live candidates remaining after the active AIS filter', async () => {
    const matched = { ...liveDetection, detection_id: 'matched-1', ais_status: 'AIS_MATCHED' }
    const unmatched = { ...liveDetection, detection_id: 'unmatched-1', ais_status: 'UNMATCHED_CANDIDATE' }
    api.getDetections.mockImplementation(({ ais_status } = {}) =>
      Promise.resolve(ais_status ? [matched] : [matched, unmatched]))

    render(<App />)
    await waitFor(() => expect(screen.getByText('unmatched-1')).toBeInTheDocument())
    fireEvent.change(screen.getByLabelText('AIS Status'), { target: { value: 'AIS_MATCHED' } })
    await waitFor(() => expect(screen.getByText('matched-1')).toBeInTheDocument())
    await waitFor(() => expect(api.getDetections).toHaveBeenLastCalledWith({
      ais_status: 'AIS_MATCHED',
      limit: 5000,
    }))

    fireEvent.click(screen.getByRole('button', { name: 'Download CSV' }))
    expect(downloads.downloadDetectionsCsv).toHaveBeenCalledWith([matched], 'LIVE')
    fireEvent.click(screen.getByRole('button', { name: 'Download GeoJSON' }))
    expect(downloads.downloadDetectionsGeoJson).toHaveBeenCalledWith([matched], 'LIVE')
  })
})
