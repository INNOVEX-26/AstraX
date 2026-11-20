from __future__ import annotations
import rasterio
import json, os, urllib.request, urllib.error
import logging
import math
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


def _utc_now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _quality(crs, lat, lon, geometry=None, transformation_failed=False):
    if transformation_failed:
        return 'POOR'
    if crs is None or lat is None or lon is None:
        return 'UNKNOWN'
    try:
        from pyproj import CRS
        CRS.from_user_input(crs)
        lat, lon = float(lat), float(lon)
    except Exception:
        return 'POOR'
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        return 'POOR'
    if geometry is not None:
        try:
            coords = geometry['coordinates'][0]
            points = [(float(point[0]), float(point[1])) for point in coords]
            if (geometry.get('type') != 'Polygon' or len(points) < 4 or points[0] != points[-1]
                    or any(not math.isfinite(x) or not math.isfinite(y) or not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in points)):
                return 'POOR'
        except Exception:
            return 'POOR'
    # Coordinate plausibility establishes validity, not positional accuracy.
    return 'UNKNOWN'


def _raster_scene_metadata(source_path: str):
    path = Path(source_path)
    if not path.exists() or path.suffix.lower() not in {'.tif', '.tiff'}:
        return {}
    try:
        with rasterio.open(path) as ds:
            bounds = ds.bounds
            crs = ds.crs
            if crs:
                from rasterio.warp import transform_bounds
                b = transform_bounds(crs, 'EPSG:4326', bounds.left, bounds.bottom, bounds.right, bounds.top, densify_pts=21)
                footprint = {'min_longitude': float(b[0]), 'min_latitude': float(b[1]),
                             'max_longitude': float(b[2]), 'max_latitude': float(b[3])}
            else:
                footprint = None
            tags = {k.lower(): v for k, v in ds.tags().items()}
            time_value = next((tags[k] for k in ('acquisition_time_utc','starttime','start_time','datetime','date_time') if k in tags), None)
            return {'crs': crs.to_string() if crs else None, 'footprint_bbox': footprint,
                    'acquisition_time_utc': time_value}
    except Exception as exc:
        # Preserve metadata fallback while reporting only the failure class; backend
        # and file errors can contain URLs or other sensitive configuration.
        logger.warning("Could not read raster scene metadata for %s (%s); using fallback metadata",
                       path.name, type(exc).__name__)
        return {}

def _bbox(scene_detections):
    lats = [d.get('latitude') for d in scene_detections if d.get('latitude') is not None]
    lons = [d.get('longitude') for d in scene_detections if d.get('longitude') is not None]
    if not lats or not lons:
        return None
    return {'min_longitude': min(lons), 'min_latitude': min(lats),
            'max_longitude': max(lons), 'max_latitude': max(lats)}


def export_batch(detection_report: dict, output_path: str | Path, scene_metadata: dict | None = None,
                provenance: str = 'UNKNOWN') -> dict:
    """Convert Person 1 detector report to the shared API v1 batch contract."""
    source = detection_report.get('input', 'unknown-scene')
    scene_id = detection_report.get('scene_id') or Path(source).stem
    raw_dets = detection_report.get('detections', [])
    meta = scene_metadata or {}
    raster_meta = _raster_scene_metadata(source)
    scene = {
        'scene_id': meta.get('scene_id', scene_id),
        'platform': meta.get('platform', 'UNKNOWN'),
        'product_type': meta.get('product_type', 'UNKNOWN'),
        'acquisition_time_utc': meta.get('acquisition_time_utc', raster_meta.get('acquisition_time_utc')),
        'data_provenance': meta.get('data_provenance', provenance),
        'crs': meta.get('crs', raster_meta.get('crs', 'EPSG:4326')),
        'footprint_bbox': meta.get('footprint_bbox', raster_meta.get('footprint_bbox')),
    }
    dets = []
    for i, d in enumerate(raw_dets, 1):
        lat, lon = d.get('latitude'), d.get('longitude')
        conf = float(d.get('confidence', 0.0))
        pixels = d.get('bbox_px')
        details = d.get('detector_details') or {}
        exported = {
            'detection_id': d.get('detection_id') or f'DET-{i:06d}',
            'latitude': lat, 'longitude': lon,
            'confidence': max(0.0, min(1.0, conf)),
            'bbox_pixels': pixels,
            'estimated_length_m': None,
            'cfar_confirmed': bool(str(d.get('detector', '')).upper().startswith('CFAR')),
            'repeat_count': 1,
            'geolocation_quality': _quality(
                d.get('crs'), lat, lon, d.get('footprint_geojson'),
                bool(d.get('geolocation_transform_error')),
            ),
            # Local crop paths are not server evidence IDs; keep nullable until upload is implemented.
            'evidence_id': None,
        }
        footprint = d.get('footprint_geojson')
        if footprint is not None:
            exported['footprint_geojson'] = footprint
        dets.append(exported)
    detector_name = detection_report.get('detector', 'UNKNOWN').upper()
    batch = {
        'schema_version': '1.0',
        'batch_id': meta.get('batch_id', f"batch-{scene['scene_id']}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"),
        'scene': scene,
        'detector': {'name': detector_name, 'version': meta.get('detector_version', '0.1'), 'model_name': meta.get('model_name')},
        'detections': dets,
        'created_at_utc': _utc_now(),
        'source_report': str(detection_report.get('input', '')),
    }
    out = Path(output_path); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(batch, indent=2) + '\n', encoding='utf-8')
    return batch


def send_batch(batch_path: str | Path, backend_url: str | None = None, timeout: float = 8.0,
               pending_dir: str | Path = 'outputs/pending_batches') -> dict:
    """Send batch. If backend is unavailable, preserve a retry copy locally."""
    backend = (backend_url or os.getenv('MARITIME_BACKEND_URL', 'http://127.0.0.1:8000')).rstrip('/')
    path = Path(batch_path)
    payload = path.read_bytes()
    request = urllib.request.Request(backend + '/api/v1/detections/bulk', data=payload,
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode('utf-8', errors='replace')
            return {'status': 'sent', 'http_status': response.status, 'response': body}
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            detail = exc.read(512).decode('utf-8', errors='replace').replace('\n', ' ').strip()
        except OSError:
            detail = ''
        # Avoid echoing endpoint URLs or request headers, which may contain credentials.
        error = f'HTTP {status}' + (f': {detail}' if detail else '')
        pending = Path(pending_dir); pending.mkdir(parents=True, exist_ok=True)
        saved = pending / path.name
        saved.write_bytes(payload)
        retryable = status in (408, 429) or 500 <= status <= 599
        logger.warning('Batch submission received HTTP %s; retained at %s (retryable=%s)', status, saved, retryable)
        return {'status': 'queued_local' if retryable else 'failed_http', 'http_status': status,
                'pending_file': str(saved.resolve()), 'error': error, 'retryable': retryable}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        pending = Path(pending_dir); pending.mkdir(parents=True, exist_ok=True)
        saved = pending / path.name
        saved.write_bytes(payload)
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        error = type(reason).__name__
        logger.warning('Batch submission transport failure (%s); retained at %s', error, saved)
        return {'status': 'queued_local', 'pending_file': str(saved.resolve()), 'error': error, 'retryable': True}


def retry_pending(backend_url: str | None = None, pending_dir: str | Path = 'outputs/pending_batches', timeout: float = 8.0) -> dict:
    folder = Path(pending_dir)
    files = sorted(folder.glob('*.json')) if folder.exists() else []
    results = []
    for p in files:
        result = send_batch(p, backend_url, timeout, pending_dir)
        results.append({'file': p.name, **result})
        if result.get('status') == 'sent':
            p.unlink(missing_ok=True)
    return {'attempted': len(files), 'results': results}
