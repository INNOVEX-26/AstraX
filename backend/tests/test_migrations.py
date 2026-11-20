from sqlalchemy import create_engine, inspect, text

from app.db import init_db
from app.models import Detection


def test_legacy_sqlite_database_is_migrated_without_losing_rows(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TABLE batches (
                batch_id VARCHAR PRIMARY KEY, schema_version VARCHAR NOT NULL,
                scene_id VARCHAR NOT NULL, platform VARCHAR, product_type VARCHAR,
                acquisition_time_utc DATETIME NOT NULL, data_provenance VARCHAR NOT NULL,
                crs VARCHAR NOT NULL, footprint_bbox JSON, detector_name VARCHAR NOT NULL,
                detector_version VARCHAR, detector_model_name VARCHAR, payload_hash VARCHAR NOT NULL,
                received_at DATETIME NOT NULL
            )
        """)
        conn.exec_driver_sql("""
            CREATE TABLE detections (
                id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id VARCHAR NOT NULL REFERENCES batches(batch_id),
                detection_id VARCHAR NOT NULL, latitude FLOAT NOT NULL, longitude FLOAT NOT NULL,
                confidence FLOAT NOT NULL, bbox_pixels JSON, estimated_length_m FLOAT,
                cfar_confirmed BOOLEAN NOT NULL, repeat_count INTEGER NOT NULL,
                geolocation_quality VARCHAR NOT NULL, evidence_id VARCHAR, ais_status VARCHAR,
                ais_source VARCHAR, ais_data_provenance VARCHAR, nearest_ais_distance_km FLOAT,
                nearest_ais_timestamp_utc DATETIME, risk_score INTEGER, risk_reasons JSON,
                review_label VARCHAR, risk_breakdown JSON,
                CONSTRAINT uq_batch_detection UNIQUE(batch_id, detection_id)
            )
        """)
        for batch_id in ("old-batch-1", "old-batch-2"):
            conn.execute(text("""
                INSERT INTO batches VALUES
                (:id, '1.0', :scene, NULL, NULL, '2026-11-20 04:30:00', 'SYNTHETIC',
                 'EPSG:4326', NULL, 'CFAR', NULL, NULL, 'hash', '2026-11-20 04:30:00')
            """), {"id": batch_id, "scene": batch_id})
            conn.execute(text("""
                INSERT INTO detections
                (batch_id,detection_id,latitude,longitude,confidence,cfar_confirmed,repeat_count,geolocation_quality)
                VALUES (:batch_id,'DET-000001',13.0,80.0,0.9,1,1,'GOOD')
            """), {"batch_id": batch_id})

    init_db(engine)
    columns = {item["name"]: item for item in inspect(engine).get_columns("batches")}
    assert columns["acquisition_time_utc"]["nullable"] is True
    assert columns["crs"]["nullable"] is True
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT COUNT(*) FROM batches")) == 2
        rows = conn.execute(text("SELECT detection_id, source_detection_id FROM detections ORDER BY id")).all()
    assert rows[0] == ("DET-000001", None)
    assert rows[1][0].startswith("legacy-")
    assert rows[1][1] == "DET-000001"
    engine.dispose()
