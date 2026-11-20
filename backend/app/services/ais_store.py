import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from app.config import AIS_COVERAGE_PATH, AIS_CSV_PATH
from app.services.ais_loader import AisLoadReport, AisRecord, load_ais_csv
from app.services.coverage import AisCoverage, load_coverage

log = logging.getLogger("maritime.ais")


@dataclass
class AisStore:
    records: list[AisRecord] = field(default_factory=list)
    coverage: Optional[AisCoverage] = None
    csv_report: AisLoadReport = field(default_factory=AisLoadReport)
    coverage_error: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    def coverage_applies(self, latitude: float, longitude: float, when: datetime) -> bool:
        """
        Can we say 'AIS would normally have seen a ship here, then'?
        Needs BOTH usable AIS records AND explicit coverage metadata that
        contains the point and time. An empty AIS file never implies coverage.
        """
        if not self.records or self.coverage is None:
            return False
        return self.coverage.covers(latitude, longitude, when)

    @property
    def provenance(self) -> Optional[str]:
        """SYNTHETIC wins: demo data must never be labelled REAL."""
        cov_synthetic = self.coverage is not None and self.coverage.data_provenance == "SYNTHETIC"
        if cov_synthetic or any(r.is_synthetic for r in self.records):
            return "SYNTHETIC"
        if self.coverage is not None and self.records:
            return "REAL"
        return None

    @property
    def source_name(self) -> Optional[str]:
        return self.coverage.source_name if self.coverage else None


def load_ais_store(csv_path=AIS_CSV_PATH, coverage_path=AIS_COVERAGE_PATH) -> AisStore:
    records, report = load_ais_csv(csv_path)
    cov = load_coverage(coverage_path)
    store = AisStore(
        records=records, coverage=cov.coverage, csv_report=report, coverage_error=cov.error
    )

    if report.error:
        store.warnings.append(report.error)
    if cov.error:
        store.warnings.append(cov.error)
    if cov.coverage is not None and not records:
        store.warnings.append(
            "coverage is declared but there are no usable AIS records: "
            "detections will be AIS_DATA_UNAVAILABLE"
        )
    if records and cov.coverage is None:
        store.warnings.append(
            "AIS records loaded but no valid coverage metadata: "
            "detections will be AIS_DATA_UNAVAILABLE"
        )
    if cov.coverage is not None and cov.coverage.data_provenance == "REAL":
        n_synth = sum(1 for r in records if r.is_synthetic)
        if n_synth:
            store.warnings.append(
                f"coverage says REAL but {n_synth} AIS row(s) are marked synthetic: "
                "treating the data as SYNTHETIC"
            )
    for w in store.warnings:
        log.warning("AIS: %s", w)
    return store


_store: Optional[AisStore] = None


def init_ais_store() -> AisStore:
    global _store
    _store = load_ais_store()
    return _store


def get_ais_store() -> AisStore:
    """FastAPI dependency (tests can override it)."""
    if _store is None:
        return init_ais_store()
    return _store