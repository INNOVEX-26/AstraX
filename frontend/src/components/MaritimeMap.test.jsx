import { render, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import MaritimeMap from './MaritimeMap'

const leaflet = vi.hoisted(() => {
  const mapInstance = {}
  mapInstance.setView = vi.fn(() => mapInstance)
  mapInstance.fitBounds = vi.fn()
  mapInstance.flyTo = vi.fn()
  mapInstance.remove = vi.fn()

  const tile = {}
  tile.addTo = vi.fn(() => tile)
  tile.on = vi.fn()

  const layer = {}
  layer.addTo = vi.fn(() => layer)
  layer.clearLayers = vi.fn()

  const markers = []
  const marker = vi.fn(() => {
    const item = { handlers: {} }
    item.addTo = vi.fn(() => item)
    item.bindPopup = vi.fn(() => item)
    item.on = vi.fn((event, handler) => { item.handlers[event] = handler; return item })
    markers.push(item)
    return item
  })
  return {
    map: vi.fn(() => mapInstance), tileLayer: vi.fn(() => tile), layerGroup: vi.fn(() => layer),
    marker, markers, mapInstance, tile,
  }
})

vi.mock('leaflet', () => ({
  default: {
    map: leaflet.map,
    tileLayer: leaflet.tileLayer,
    layerGroup: leaflet.layerGroup,
    marker: leaflet.marker,
    divIcon: vi.fn(() => ({})),
  },
}))

const detection = {
  detection_id: 'scene:det-1', latitude: 13.2, longitude: 80.4,
  confidence: 0.8, ais_status: 'UNMATCHED_CANDIDATE', review_priority_score: 55,
}

beforeEach(() => {
  vi.clearAllMocks()
  leaflet.markers.length = 0
})

describe('interactive Leaflet map', () => {
  it('keeps OSM attribution, fits displayed detections, and selects a marker', async () => {
    const onSelectDetection = vi.fn()
    render(<MaritimeMap detections={[detection]} onSelectDetection={onSelectDetection} onTileStatusChange={vi.fn()} />)

    await waitFor(() => expect(leaflet.marker).toHaveBeenCalledOnce())
    expect(leaflet.tileLayer).toHaveBeenCalledWith(
      'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
      { attribution: '&copy; OpenStreetMap contributors' },
    )
    expect(leaflet.mapInstance.fitBounds).toHaveBeenCalledWith([[13.2, 80.4]], { padding: [50, 50], maxZoom: 10 })
    leaflet.markers[0].handlers.click()
    expect(onSelectDetection).toHaveBeenCalledWith(detection)
    expect(leaflet.markers[0].bindPopup.mock.calls[0][0].textContent).toContain('Unmatched Candidate')
  })

  it('moves to the selected detection', async () => {
    const onTileStatusChange = vi.fn()
    const onSelectDetection = vi.fn()
    const { rerender } = render(<MaritimeMap detections={[detection]} onSelectDetection={onSelectDetection} onTileStatusChange={onTileStatusChange} />)
    rerender(<MaritimeMap detections={[detection]} selectedDetection={detection} onSelectDetection={onSelectDetection} onTileStatusChange={onTileStatusChange} />)
    await waitFor(() => expect(leaflet.mapInstance.flyTo).toHaveBeenCalledWith([13.2, 80.4], 11, { duration: 0.8 }))
  })
})
