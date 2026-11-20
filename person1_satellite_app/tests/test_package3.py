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
    assert b['detections'][0]['cfar_confirmed'] is True
    assert b['detections'][0]['geolocation_quality']=='UNKNOWN'
    assert b['detections'][1]['geolocation_quality']=='UNKNOWN'
    assert b['detections'][1]['latitude'] is None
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
    assert 'footprint_geojson' not in batch['detections'][1]


def test_export_does_not_invent_scene_metadata(tmp_path):
    b=export_batch(sample_report(),tmp_path/'out.json')
    assert b['scene']['acquisition_time_utc'] is None
    assert b['scene']['footprint_bbox'] is None
    assert b['scene']['data_provenance']=='UNKNOWN'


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
    assert batch['scene']['crs'] == 'EPSG:4326'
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
    assert Path(result['pending_file']).read_text()==source.read_text()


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
