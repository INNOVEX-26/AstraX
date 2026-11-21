from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import DATABASE_URL
from app.models import Base

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(target_engine=engine) -> None:
    Base.metadata.create_all(target_engine)
    if target_engine.dialect.name == "sqlite":
        _migrate_sqlite_schema(target_engine)


def _migrate_sqlite_schema(target_engine=engine) -> None:
    """Apply additive/rebuild migrations without dropping existing records."""
    inspector = inspect(target_engine)
    if "batches" not in inspector.get_table_names() or "detections" not in inspector.get_table_names():
        return

    batch_columns = {c["name"]: c for c in inspector.get_columns("batches")}
    detection_columns = {c["name"] for c in inspector.get_columns("detections")}
    additions = {
        "source_detection_id": "VARCHAR",
        "ais_status_reason": "VARCHAR",
        "ais_candidate_count": "INTEGER",
        "nearest_ais_mmsi": "VARCHAR",
        "ais_interpolation_applied": "BOOLEAN",
        "ais_interpolation_uncertainty_km": "FLOAT",
        "polarization": "VARCHAR",
        "coastal_classification": "VARCHAR",
        "shoreline_distance_m": "FLOAT",
        "candidate_review_priority_score": "FLOAT",
        "candidate_review_priority": "VARCHAR",
        "candidate_review_breakdown": "JSON",
        "candidate_review_reasons": "JSON",
        "review_state": "VARCHAR NOT NULL DEFAULT 'PENDING_REVIEW'",
    }
    missing = {name: type_sql for name, type_sql in additions.items() if name not in detection_columns}
    if missing:
        with target_engine.begin() as conn:
            for name, type_sql in missing.items():
                conn.execute(text(f"ALTER TABLE detections ADD COLUMN {name} {type_sql}"))

    acquisition = batch_columns.get("acquisition_time_utc")
    crs = batch_columns.get("crs")
    needs_batch_rebuild = (
        acquisition is not None and not acquisition.get("nullable", True)
    ) or (crs is not None and not crs.get("nullable", True))
    if needs_batch_rebuild:
        # SQLite cannot change NOT NULL in place. Rebuild only the batch table;
        # detections keep their foreign key to the stable `batches` name.
        with target_engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
            trans = conn.begin()
            try:
                conn.exec_driver_sql("""
                    CREATE TABLE batches__new (
                        batch_id VARCHAR NOT NULL PRIMARY KEY,
                        schema_version VARCHAR NOT NULL,
                        scene_id VARCHAR NOT NULL,
                        platform VARCHAR,
                        product_type VARCHAR,
                        acquisition_time_utc DATETIME,
                        data_provenance VARCHAR NOT NULL,
                        crs VARCHAR,
                        footprint_bbox JSON,
                        detector_name VARCHAR NOT NULL,
                        detector_version VARCHAR,
                        detector_model_name VARCHAR,
                        payload_hash VARCHAR NOT NULL,
                        received_at DATETIME NOT NULL
                    )
                """)
                conn.exec_driver_sql("""
                    INSERT INTO batches__new
                    (batch_id, schema_version, scene_id, platform, product_type,
                     acquisition_time_utc, data_provenance, crs, footprint_bbox,
                     detector_name, detector_version, detector_model_name,
                     payload_hash, received_at)
                    SELECT batch_id, schema_version, scene_id, platform, product_type,
                           acquisition_time_utc, data_provenance, crs, footprint_bbox,
                           detector_name, detector_version, detector_model_name,
                           payload_hash, received_at
                    FROM batches
                """)
                conn.exec_driver_sql("DROP TABLE batches")
                conn.exec_driver_sql("ALTER TABLE batches__new RENAME TO batches")
                trans.commit()
            except Exception:
                trans.rollback()
                raise
            finally:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")

    with target_engine.begin() as conn:
        rows = conn.exec_driver_sql(
            "SELECT id, batch_id, detection_id, source_detection_id FROM detections ORDER BY id"
        ).all()
        seen = set()
        import hashlib
        for row in rows:
            record_id, batch_id, detection_id, source_id = row
            if detection_id in seen:
                source_id = source_id or detection_id
                suffix = hashlib.sha256(f"{batch_id}\0{detection_id}".encode()).hexdigest()[:32]
                detection_id = f"legacy-{suffix}"
                conn.execute(text(
                    "UPDATE detections SET detection_id=:detection_id, source_detection_id=:source_id WHERE id=:id"
                ), {"detection_id": detection_id, "source_id": source_id, "id": record_id})
            seen.add(detection_id)
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_detection_id_global ON detections (detection_id)"
        )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
