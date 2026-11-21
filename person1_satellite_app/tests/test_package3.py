import json
from pathlib import Path
from unittest.mock import patch
import urllib.error

from person1_app.integration import export_batch, send_batch, retry_pending


def sample_report():
    return {
      'status':'completed','input':'scene_real_or_synthetic.tif','detector':'cfar','detection_count':2,
      'detections':[
        {'detection_id':'DET-000001','latitude':12.2,'longitude':80.4,'confidence':0.88,
         'bbox_px':[10,20,30,40],'crs':'EPSG:32644','detector':'CFAR','detector_details':{'candidate_count':1}},
        {'detection_id':'DET-000002','latitude':None,'longitude':None,'confidence':0.2,
         'bbox_px':[50,60,70,80],'crs':None,'detector':'CFAR','detector_details':{}},
      ]
    }


def test_export_contract(tmp_path):
    out=tmp_path/'batch.json'
    b=export_batch(sample_report(),out,{'scene_id':'S1A_TEST','platform':'Sentinel-1A','product_type':'IW_GRDH_1S',
       'acquisition_time_utc':'2026-11-20T04:30:00Z','data_provenance':'SYNTHETIC','crs':'EPSG:4326',
       'footprint_bbox':{'min_longitude':80,'min_latitude':12,'max_longitude':81,'max_latitude':13}},'SYNTHETIC')
    assert b['schema_version']=='1.0'
    assert b['scene']['data_provenance']=='SYNTHETIC'
    assert b['scene']['footprint_bbox']['min_longitude']==80
    assert b['detections'][0]['cfar_confirmed'] is False
    assert b['detections'][0]['geolocation_quality']=='UNKNOWN'
    assert b['detections'][0]['source_detection_id']=='DET-000001'
    assert b['detections'][0]['detection_id']=='S1A_TEST:DET-000001'
    assert b['skipped_detections']==[{'source_detection_id':'DET-000002','reason':'missing_or_invalid_geographic_coordinates'}]
    assert json.loads(out.read_text())==b


def test_geolocation_quality_requires_more_than_plausible_coordinates(tmp_path):
    from person1_app.integration import _quality
    assert _quality('EPSG:4326', 12.2, 80.4) == 'UNKNOWN'
    assert _quality(None, 12.2, 80.4) == 'UNKNOWN'
    assert _quality('not-a-crs', 12.2, 80.4) == 'POOR'
    assert _quality('EPSG:4326', 100, 80.4) == 'POOR'
    assert _quality('EPSG:4326', 12.2, 80.4, transformation_failed=True) == 'POOR'
    invalid = {'type': 'Polygon', 'coordinates': [[[0, 0], [1, 1], [1, 0]]]}
    assert _quality('EPSG:4326', 0.5, 0.5, invalid) == 'POOR'
    assert _quality('EPSG:4326', 12.2, 80.4, None) == 'UNKNOWN'


def test_export_carries_detection_footprint_and_keeps_legacy_fields(tmp_path):
    report = sample_report()
    polygon = {'type': 'Polygon', 'coordinates': [[[80, 12], [80.1, 12], [80.1, 12.1], [80, 12.1], [80, 12]] ]}
    report['detections'][0]['footprint_geojson'] = polygon
    batch = export_batch(report, tmp_path / 'batch.json')
    detection = batch['detections'][0]
    assert detection['footprint_geojson'] == polygon
    assert detection['latitude'] == 12.2 and detection['longitude'] == 80.4
    assert detection['bbox_pixels'] == [10, 20, 30, 40]
    assert len(batch['detections']) == 1
    assert batch['skipped_detections'][0]['source_detection_id'] == 'DET-000002'


def test_export_does_not_invent_scene_metadata(tmp_path):
    b=export_batch(sample_report(),tmp_path/'out.json')
    assert b['scene']['acquisition_time_utc'] is None
    assert b['scene']['footprint_bbox'] is None
    assert b['scene']['data_provenance']=='UNKNOWN'


def test_polarization_export_keeps_source_id_and_namespaces_backend_id(tmp_path):
    records = [{
        'detection_id': 'DET-000001', 'latitude': 13.0, 'longitude': 80.0,
        'confidence': 0.8, 'bbox_px': [1, 2, 4, 5],
        'coastal_screening': {'classification': 'OPEN_WATER', 'distance_to_coastline_m': 2345.0},
    }]
    assessment = {'review_score': 64.5, 'review_priority': 'MEDIUM',
                  'heuristic_components': {'ratio_score': 0.5}, 'reasons': ['small-component']}
    vv = export_batch({'input': 'scene.tif', 'scene_id': 'same-scene', 'band': 1, 'detections': records,
                       'review': {'detections': [{'detection_id': 'DET-000001', 'review_assessment': assessment}]}},
                      tmp_path / 'vv.json', {'batch_id': 'vv-batch'}, 'REAL', tmp_path / 'evidence')
    vh = export_batch({'input': 'scene.tif', 'scene_id': 'same-scene', 'band': 2, 'detections': records,
                       'review': {'detections': [{'detection_id': 'DET-000001', 'review_assessment': assessment}]}},
                      tmp_path / 'vh.json', {'batch_id': 'vh-batch'}, 'REAL', tmp_path / 'evidence')
    vvd, vhd = vv['detections'][0], vh['detections'][0]
    assert vvd['source_detection_id'] == vhd['source_detection_id'] == 'DET-000001'
    assert vvd['detection_id'] != vhd['detection_id']
    assert vvd['polarization'] == 'VV' and vhd['polarization'] == 'VH'
    assert vvd['coastal_classification'] == 'OPEN_WATER'
    assert vvd['review_priority_score'] == 64.5
    assert vvd['review_priority_breakdown'] == {'ratio_score': 0.5}
    assert vvd['review_state'] == 'PENDING_REVIEW'


def test_export_reads_geotiff_footprint_when_available(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    raster = tmp_path / "geo.tif"
    with rasterio.open(raster, "w", driver="GTiff", width=20, height=10, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(80, 14, 0.01, 0.01)) as ds:
        ds.write(np.zeros((10,20), dtype="float32"), 1)
    report=sample_report(); report['input']=str(raster)
    b=export_batch(report,tmp_path/'geo_batch.json')
    assert b['scene']['footprint_bbox']['min_longitude']==80
    assert b['scene']['footprint_bbox']['max_longitude']==80.2
    assert b['scene']['footprint_bbox']['max_latitude']==14
    assert b['scene']['footprint_bbox']['min_latitude']==13.9


def test_raster_metadata_failure_logs_context_and_preserves_fallback(tmp_path, caplog):
    import logging
    import rasterio

    raster = tmp_path / "broken_scene.tif"
    raster.write_bytes(b"not a raster")
    with patch.object(rasterio, 'open', side_effect=RuntimeError('token=secret-value')):
        batch = export_batch(sample_report() | {'input': str(raster)}, tmp_path / 'fallback.json')
    assert batch['scene']['footprint_bbox'] is None
    assert batch['scene']['crs'] is None
    assert 'broken_scene.tif' in caplog.text
    assert 'RuntimeError' in caplog.text
    assert 'secret-value' not in caplog.text


def test_missing_non_geotiff_metadata_fallback_is_quiet(tmp_path, caplog):
    from person1_app.integration import _raster_scene_metadata
    assert _raster_scene_metadata(str(tmp_path / 'missing.json')) == {}
    assert not caplog.records


def test_offline_send_queues(tmp_path):
    source=tmp_path/'batch.json'; source.write_text('{"batch_id":"x"}')
    with patch('urllib.request.urlopen', side_effect=urllib.error.URLError('offline')):
        result=send_batch(source,'http://localhost:8000',0.1,tmp_path/'pending')
    assert result['status']=='queued_local'
    assert json.loads(Path(result['pending_file']).read_text()) == json.loads(source.read_text())


def test_retry_pending_removes_sent(tmp_path):
    folder=tmp_path/'pending'; folder.mkdir(); f=folder/'one.json'; f.write_text('{}')
    class FakeResponse:
        status=200
        def __enter__(self): return self
        def __exit__(self,*args): return None
        def read(self): return b'{"accepted":1}'
    with patch('urllib.request.urlopen',return_value=FakeResponse()):
        result=retry_pending('http://localhost:8000',folder)
    assert result['attempted']==1
    assert result['results'][0]['status']=='sent'
    assert not f.exists()


def test_send_uploads_png_evidence_then_submits_idempotent_batch(tmp_path):
    evidence = tmp_path / 'DET-000001.png'
    evidence.write_bytes(b'\x89PNG\r\n\x1a\nsynthetic-png')
    report = sample_report()
    report['detections'][0]['evidence_png_path'] = str(evidence)
    batch_path = tmp_path / 'batch.json'
    export_batch(report, batch_path, {'scene_id': 'S1A_TEST', 'data_provenance': 'SYNTHETIC'},
                 evidence_dir=tmp_path)

    requests = []

    class FakeResponse:
        status = 200
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return self.body

    def open_request(request, timeout):
        requests.append(request)
        if request.full_url.endswith('/api/v1/evidence'):
            assert request.get_header('Content-type').startswith('multipart/form-data')
            return FakeResponse(b'{"evidence_id":"evi-123"}')
        assert request.full_url.endswith('/api/v1/detections/bulk')
        return FakeResponse(b'{"accepted":1}')

    with patch('urllib.request.urlopen', side_effect=open_request):
        result = send_batch(batch_path, 'http://localhost:8000', pending_dir=tmp_path / 'pending')

    assert result['status'] == 'sent'
    assert len(requests) == 2
    saved = json.loads(batch_path.read_text())
    assert saved['detections'][0]['evidence_id'] == 'evi-123'


def test_batch_failure_retains_uploaded_evidence_id_for_retry(tmp_path):
    evidence = tmp_path / 'DET-000001.png'
    evidence.write_bytes(b'\x89PNG\r\n\x1a\nsynthetic-png')
    report = sample_report()
    report['detections'][0]['evidence_png_path'] = str(evidence)
    batch_path = tmp_path / 'batch.json'
    export_batch(report, batch_path, {'scene_id': 'S1A_TEST', 'data_provenance': 'SYNTHETIC'},
                 evidence_dir=tmp_path)

    class FakeResponse:
        status = 200
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return self.body

    responses = [FakeResponse(b'{"evidence_id":"evi-123"}'), urllib.error.URLError('offline')]
    with patch('urllib.request.urlopen', side_effect=responses):
        result = send_batch(batch_path, 'http://localhost:8000', pending_dir=tmp_path / 'pending')

    assert result['status'] == 'queued_local'
    queued = json.loads(Path(result['pending_file']).read_text())
    assert queued['detections'][0]['evidence_id'] == 'evi-123'
    assert Path(result['pending_file']).with_suffix('.json.evidence').exists()
