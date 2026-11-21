import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const statusLabel = (status) => {
  if (status === 'AIS_MATCHED') return 'AIS Matched'
  if (status === 'UNMATCHED_CANDIDATE') return 'Unmatched Candidate'
  return 'AIS Data Unavailable'
}

const markerIcon = (detection, selected) => {
  const isPendingCandidate = detection.review_state === 'PENDING_REVIEW'
  const color = isPendingCandidate
    ? '#38bdf8'
    : detection.ais_status === 'AIS_MATCHED'
    ? '#22c55e'
    : detection.ais_status === 'UNMATCHED_CANDIDATE'
      ? '#ef4444'
      : '#eab308'
  const size = selected ? 24 : 16
  const border = `${selected ? '4px' : '2px'} ${isPendingCandidate ? 'dashed' : 'solid'} white`
  return L.divIcon({
    className: 'custom-marker',
    html: `<div style="background-color:${color};width:${size}px;height:${size}px;border-radius:50%;border:${border};box-shadow:0 0 ${selected ? '16px' : '8px'} ${color}"></div>`,
    iconSize: [size + 4, size + 4],
    iconAnchor: [(size + 4) / 2, (size + 4) / 2],
  })
}

const formatValue = (value) => value === null || value === undefined || value === '' ? 'Not available' : String(value)

const createPopup = (detection, onSelect) => {
  const root = document.createElement('div')
  const title = document.createElement('strong')
  title.textContent = detection.detection_id
  root.append(title)

  const addLine = (label, value) => {
    const line = document.createElement('div')
    line.textContent = `${label}: ${formatValue(value)}`
    root.append(line)
  }
  addLine('AIS Status', statusLabel(detection.ais_status))
  if (detection.review_state === 'PENDING_REVIEW') addLine('Record Type', 'Unverified SAR candidate; pending human review')
  addLine('Review State', detection.review_state)
  addLine('Polarization', detection.polarization)
  addLine('Coastal Class', detection.coastal_classification)
  addLine('Confidence', detection.confidence)
  addLine('Review Priority', detection.candidate_review_priority_score ?? detection.review_priority_score ?? detection.risk_score)

  const button = document.createElement('button')
  button.type = 'button'
  button.textContent = 'View Details'
  button.addEventListener('click', () => onSelect(detection))
  root.append(button)
  return root
}

function MapLegend() {
  return (
    <div className="map-legend-control">
      <div className="map-legend">
        <h4>Map Legend</h4>
        <div className="legend-item"><span className="legend-dot pending" />Unverified SAR candidate</div>
        <div className="legend-item"><span className="legend-dot matched" />AIS Matched</div>
        <div className="legend-item"><span className="legend-dot unmatched" />Unmatched Candidate</div>
        <div className="legend-item"><span className="legend-dot unavailable" />AIS Data Unavailable</div>
        <div className="legend-item"><span className="legend-dot selected" />Selected Detection</div>
      </div>
    </div>
  )
}

export default function MaritimeMap({ detections, selectedDetection, onSelectDetection, onTileStatusChange }) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const markerLayerRef = useRef(null)
  const selectRef = useRef(onSelectDetection)

  useEffect(() => {
    selectRef.current = onSelectDetection
  }, [onSelectDetection])

  useEffect(() => {
    if (!containerRef.current) return undefined
    const map = L.map(containerRef.current, { scrollWheelZoom: true }).setView([13.3, 80.5], 8)
    const tileLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map)
    tileLayer.on('tileerror', () => onTileStatusChange(true))
    tileLayer.on('tileload', () => onTileStatusChange(false))
    mapRef.current = map
    markerLayerRef.current = L.layerGroup().addTo(map)

    return () => {
      markerLayerRef.current = null
      mapRef.current = null
      map.remove()
    }
  }, [onTileStatusChange])

  useEffect(() => {
    const map = mapRef.current
    const layer = markerLayerRef.current
    if (!map || !layer) return
    layer.clearLayers()
    const bounds = []

    detections.forEach((detection) => {
      const position = [Number(detection.latitude), Number(detection.longitude)]
      bounds.push(position)
      const selected = selectedDetection?.detection_id === detection.detection_id
      const marker = L.marker(position, { icon: markerIcon(detection, selected) })
      marker.bindPopup(createPopup(detection, (item) => selectRef.current(item)))
      marker.on('click', () => selectRef.current(detection))
      marker.addTo(layer)
    })

    if (selectedDetection && Number.isFinite(Number(selectedDetection.latitude)) && Number.isFinite(Number(selectedDetection.longitude))) {
      map.flyTo([Number(selectedDetection.latitude), Number(selectedDetection.longitude)], 11, { duration: 0.8 })
    } else if (bounds.length) {
      map.fitBounds(bounds, { padding: [50, 50], maxZoom: 10 })
    }
  }, [detections, selectedDetection])

  return (
    <>
      <div ref={containerRef} aria-label="Interactive maritime detection map" />
      <MapLegend />
    </>
  )
}
