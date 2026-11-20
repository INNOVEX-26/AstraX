from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends

from app.services.ais_store import AisStore, get_ais_store

router = APIRouter(prefix="/api/v1", tags=["ais"])


def _z(dt: Optional[datetime]) -> Optional[str]:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


@router.get("/ais/status")
def ais_status(store: AisStore = Depends(get_ais_store)):
    cov = store.coverage
    rep = store.csv_report
    return {
        "ais_records_loaded": len(store.records),
        "csv_rows_total": rep.rows_total,
        "csv_rows_skipped": rep.rows_skipped,
        "csv_skipped_by_reason": rep.skipped_by_reason,
        "csv_error": rep.error,
        "coverage_loaded": cov is not None,
        "coverage_declared": bool(cov and cov.coverage_declared),
        "coverage_error": store.coverage_error,
        "source_name": store.source_name,
        "data_provenance": store.provenance,
        "time_start_utc": _z(cov.time_start_utc) if cov else None,
        "time_end_utc": _z(cov.time_end_utc) if cov else None,
        "bbox": cov.bbox.model_dump() if cov else None,
        "coverage_notes": cov.coverage_notes if cov else None,
        "coverage_semantics": "Declared data availability only; not a guarantee of radio reception.",
        "warnings": store.warnings,
    }
