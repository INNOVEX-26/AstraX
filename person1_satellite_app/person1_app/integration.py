from __future__ import annotations
import rasterio
import json, os, urllib.request, urllib.error, uuid, hashlib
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


def _global_detection_id(scene_id: str, source_id: str) -> str:
    digest = hashlib.sha256(f'{scene_id}\0{source_id}'.encode('utf-8')).hexdigest()[:20]
    readable = f'{scene_id}:{source_id}'
    return readable if len(readable) <= 180 else f'DET-{digest}'


def export_batch(detection_report: dict, output_path: str | Path, scene_metadata: dict | None = None,
                provenance: str = 'UNKNOWN', evidence_dir: str | Path = 'outputs/review/crops') -> dict:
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
        'crs': meta.get('crs', raster_meta.get('crs')),
        'footprint_bbox': meta.get('footprint_bbox', raster_meta.get('footprint_bbox')),
    }
    dets = []
    skipped = []
    evidence_manifest = {}
    evidence_root = Path(evidence_dir).resolve()
    report_band = detection_report.get('band')
    polarization = {1: 'VV', 2: 'VH'}.get(report_band)
    report_assessments = {
        str(item.get('detection_id')): item.get('review_assessment')
        for item in (detection_report.get('review') or {}).get('detections', [])
        if item.get('detection_id') and item.get('review_assessment')
    }
    for i, d in enumerate(raw_dets, 1):
        try:
            lat, lon = float(d.get('latitude')), float(d.get('longitude'))
        except (TypeError, ValueError):
            lat = lon = None
        if lat is None or lon is None or not (math.isfinite(lat) and math.isfinite(lon)
                                               and -90 <= lat <= 90 and -180 <= lon <= 180):
            skipped.append({'source_detection_id': d.get('detection_id') or f'DET-{i:06d}',
                            'reason': 'missing_or_invalid_geographic_coordinates'})
            continue
        conf = float(d.get('confidence', 0.0))
        pixels = d.get('bbox_px')
        details = d.get('detector_details') or {}
        source_id = str(d.get('detection_id') or f'DET-{i:06d}')
        # VV and VH reports may reuse their local IDs. Keep the original source ID
        # intact while namespacing backend IDs by polarization for global uniqueness.
        scoped_id = f'{source_id}:{polarization}' if polarization else source_id
        detection_id = _global_detection_id(str(scene['scene_id']), scoped_id)
        coastal = d.get('coastal_screening') or {}
        assessment = d.get('review_assessment') or report_assessments.get(source_id) or {}
        exported = {
            'detection_id': detection_id,
            'source_detection_id': source_id,
            'latitude': lat, 'longitude': lon,
            'confidence': max(0.0, min(1.0, conf)),
            'bbox_pixels': pixels,
            'estimated_length_m': None,
            'cfar_confirmed': False,
            'repeat_count': 1,
            'geolocation_quality': _quality(
                d.get('crs'), lat, lon, d.get('footprint_geojson'),
                bool(d.get('geolocation_transform_error')),
            ),
            'evidence_id': None,
            'polarization': polarization,
            'coastal_classification': coastal.get('classification'),
            'shoreline_distance_m': coastal.get('distance_to_coastline_m'),
            'review_priority_score': assessment.get('review_score'),
            'review_priority': assessment.get('review_priority'),
            'review_priority_breakdown': assessment.get('heuristic_components'),
            'review_reasons': assessment.get('reasons', []),
            'review_state': 'PENDING_REVIEW',
        }
        footprint = d.get('footprint_geojson')
        if footprint is not None:
            exported['footprint_geojson'] = footprint
        dets.append(exported)
        candidates = [d.get('evidence_png_path'), d.get('evidence_path'), d.get('evidence_crop')]
        candidates = [Path(p) for p in candidates if p and Path(p).suffix.lower() == '.png']
        if not candidates:
            candidates = [evidence_root / f'{Path(source_id).name}.png']
        for evidence_path in candidates:
            resolved = evidence_path.resolve()
            try:
                resolved.relative_to(evidence_root)
            except ValueError:
                continue
            if resolved.is_file():
                evidence_manifest[detection_id] = str(resolved)
                break
    detector_name = detection_report.get('detector', 'UNKNOWN').upper()
    batch = {
        'schema_version': '1.0',
        'batch_id': meta.get('batch_id', f"batch-{scene['scene_id']}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"),
        'scene': scene,
        'detector': {'name': detector_name, 'version': meta.get('detector_version', '0.1'), 'model_name': meta.get('model_name')},
        'detections': dets,
        'skipped_detections': skipped,
        'created_at_utc': _utc_now(),
    }
    out = Path(output_path); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(batch, indent=2) + '\n', encoding='utf-8')
    sidecar = out.with_suffix(out.suffix + '.evidence')
    sidecar.write_text(json.dumps(evidence_manifest, indent=2) + '\n', encoding='utf-8')
    return batch


def _multipart_evidence_request(backend: str, detection: dict, evidence_path: Path,
                                provenance: str, timeout: float) -> dict:
    boundary = 'astrax-' + uuid.uuid4().hex
    body = bytearray()
    fields = {
        'detection_id': detection['detection_id'],
        'source_scene_id': detection['_scene_id'],
        'data_provenance': provenance,
    }
    for name, value in fields.items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    max_bytes = int(os.getenv('MAX_EVIDENCE_BYTES', str(10 * 1024 * 1024)))
    if max_bytes <= 0 or evidence_path.stat().st_size > max_bytes:
        raise ValueError('PNG evidence exceeds the configured client size limit')
    content = evidence_path.read_bytes()
    body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="evidence.png"\r\nContent-Type: image/png\r\n\r\n'.encode())
    body.extend(content)
    body.extend(f'\r\n--{boundary}--\r\n'.encode())
    request = urllib.request.Request(backend + '/api/v1/evidence', data=bytes(body),
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}', 'Accept': 'application/json'}, method='POST')
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode('utf-8'))


def _save_pending(payload: dict, source_path: Path, pending_dir: str | Path, manifest: dict) -> Path:
    folder = Path(pending_dir)
    folder.mkdir(parents=True, exist_ok=True)
    saved = folder / source_path.name
    saved.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    sidecar = saved.with_suffix(saved.suffix + '.evidence')
    sidecar.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return saved


def send_batch(batch_path: str | Path, backend_url: str | None = None, timeout: float = 8.0,
               pending_dir: str | Path = 'outputs/pending_batches') -> dict:
    """Upload PNG evidence first, then submit the idempotent detection batch."""
    backend = (backend_url or os.getenv('MARITIME_BACKEND_URL', 'http://127.0.0.1:8000')).rstrip('/')
    path = Path(batch_path)
    payload = json.loads(path.read_text(encoding='utf-8'))
    sidecar = path.with_suffix(path.suffix + '.evidence')
    manifest = json.loads(sidecar.read_text(encoding='utf-8')) if sidecar.is_file() else {}
    scene = payload.get('scene', {})
    scene_id = scene.get('scene_id', '')
    provenance = scene.get('data_provenance', 'UNKNOWN')
    by_id = {d.get('detection_id'): d for d in payload.get('detections', [])}
    for detection_id, local_path in list(manifest.items()):
        detection = by_id.get(detection_id)
        if detection is None or detection.get('evidence_id'):
            continue
        try:
            candidate = Path(local_path)
            if candidate.suffix.lower() != '.png' or not candidate.is_file():
                raise FileNotFoundError('PNG evidence file is missing')
            detection['_scene_id'] = scene_id
            result = _multipart_evidence_request(backend, detection, candidate, provenance, timeout)
            detection['evidence_id'] = result['evidence_id']
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as exc:
            detection.pop('_scene_id', None)
            saved = _save_pending(payload, path, pending_dir, manifest)
            return {'status': 'queued_local', 'pending_file': str(saved.resolve()),
                    'error': f'evidence upload failed ({type(exc).__name__})', 'retryable': True}
        detection.pop('_scene_id', None)
    body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    request = urllib.request.Request(backend + '/api/v1/detections/bulk', data=body,
        headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode('utf-8', errors='replace')
            path.write_text(json.dumps(payload, indent=2) + '\n', encoding='utf-8')
            return {'status': 'sent', 'http_status': response.status, 'response': body}
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            detail = exc.read(512).decode('utf-8', errors='replace').replace('\n', ' ').strip()
        except OSError:
            detail = ''
        # Avoid echoing endpoint URLs or request headers, which may contain credentials.
        error = f'HTTP {status}' + (f': {detail}' if detail else '')
        saved = _save_pending(payload, path, pending_dir, manifest)
        retryable = status in (408, 429) or 500 <= status <= 599
        logger.warning('Batch submission received HTTP %s; retained at %s (retryable=%s)', status, saved, retryable)
        return {'status': 'queued_local' if retryable else 'failed_http', 'http_status': status,
                'pending_file': str(saved.resolve()), 'error': error, 'retryable': retryable}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        saved = _save_pending(payload, path, pending_dir, manifest)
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
            p.with_suffix(p.suffix + '.evidence').unlink(missing_ok=True)
    return {'attempted': len(files), 'results': results}
