import { afterEach, describe, expect, it, vi } from 'vitest'
import { getDetections, getSummary, evidenceContentUrl } from './api'

afterEach(() => vi.unstubAllGlobals())

describe('API service', () => {
  it('sends the dashboard filters to API v1 and reads the collection envelope', async () => {
    const fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ detections: [{ detection_id: 'scene:DET-1' }], count: 1, limit: 20 }),
    })
    vi.stubGlobal('fetch', fetch)

    const rows = await getDetections({
      batch_id: 'batch-1',
      ais_status: 'UNMATCHED_CANDIDATE',
      min_review_priority_score: 50,
      data_provenance: 'REAL',
      limit: 20,
    })

    expect(rows).toEqual([{ detection_id: 'scene:DET-1' }])
    const url = new URL(fetch.mock.calls[0][0], 'http://frontend.example')
    expect(url.pathname).toBe('/api/v1/detections')
    expect(url.searchParams.get('batch_id')).toBe('batch-1')
    expect(url.searchParams.get('ais_status')).toBe('UNMATCHED_CANDIDATE')
    expect(url.searchParams.get('min_review_priority_score')).toBe('50')
    expect(url.searchParams.get('data_provenance')).toBe('REAL')
    expect(url.searchParams.get('limit')).toBe('20')
  })

  it('reports backend errors using the standard API error shape', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      json: async () => ({ error: { code: 'NOT_FOUND', message: 'missing' } }),
    }))
    await expect(getSummary()).rejects.toMatchObject({ status: 404, code: 'NOT_FOUND' })
  })

  it('builds an absolute controlled evidence URL', () => {
    expect(evidenceContentUrl('/api/v1/evidence/id/content')).toContain('/api/v1/evidence/id/content')
  })
})
