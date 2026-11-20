import csv
import logging
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

log = logging.getLogger("maritime.ais")

REQUIRED_COLUMNS = (
    "mmsi", "timestamp_utc", "latitude", "longitude",
    "sog_knots", "cog_deg", "source", "is_synthetic",
)
MAX_SKIP_EXAMPLES = 10
_MMSI_RE = re.compile(r"[0-9]{1,15}")
_TRUE = {"true", "t", "1", "yes", "y"}
_FALSE = {"false", "f", "0", "no", "n"}


@dataclass(frozen=True)
class AisRecord:
    mmsi: str  # always a string: leading zeros must survive
    timestamp_utc: datetime  # timezone-aware, UTC
    latitude: float
    longitude: float
    sog_knots: Optional[float]
    cog_deg: Optional[float]
    source: str
    is_synthetic: bool


@dataclass
class AisLoadReport:
    file_found: bool = False
    error: Optional[str] = None  # whole-file problem (missing/empty/bad header)
    rows_total: int = 0
    rows_loaded: int = 0
    rows_skipped: int = 0
    skipped_by_reason: dict = field(default_factory=dict)
    skipped_examples: list = field(default_factory=list)

    def skip(self, line: int, reason: str) -> None:
        self.rows_skipped += 1
        self.skipped_by_reason[reason] = self.skipped_by_reason.get(reason, 0) + 1
        if len(self.skipped_examples) < MAX_SKIP_EXAMPLES:
            self.skipped_examples.append({"line": line, "reason": reason})


class RowError(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _number(text: str, reason: str, lo=None, hi=None, optional=False) -> Optional[float]:
    text = text.strip()
    if text == "":
        if optional:
            return None
        raise RowError(reason)
    try:
        value = float(text)
    except ValueError:
        raise RowError(reason)
    if not math.isfinite(value):
        raise RowError(reason)
    if (lo is not None and value < lo) or (hi is not None and value > hi):
        raise RowError(reason)
    return value


def _timestamp(text: str) -> datetime:
    t = text.strip()
    if not t:
        raise RowError("bad_timestamp")
    if t[-1] in ("Z", "z"):
        t = t[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(t)
    except ValueError:
        raise RowError("bad_timestamp")
    if dt.tzinfo is None:  # never guess a timezone
        raise RowError("naive_timestamp")
    return dt.astimezone(timezone.utc)


def _boolean(text: str) -> bool:
    t = text.strip().lower()
    if t in _TRUE:
        return True
    if t in _FALSE:
        return False
    raise RowError("bad_is_synthetic")


def _parse_row(row: list, idx: dict) -> AisRecord:
    mmsi = row[idx["mmsi"]].strip()
    if not _MMSI_RE.fullmatch(mmsi):
        raise RowError("bad_mmsi")
    source = row[idx["source"]].strip()
    if not source:
        raise RowError("missing_source")
    return AisRecord(
        mmsi=mmsi,
        timestamp_utc=_timestamp(row[idx["timestamp_utc"]]),
        latitude=_number(row[idx["latitude"]], "bad_latitude", -90, 90),
        longitude=_number(row[idx["longitude"]], "bad_longitude", -180, 180),
        sog_knots=_number(row[idx["sog_knots"]], "bad_sog", lo=0, optional=True),
        cog_deg=_number(row[idx["cog_deg"]], "bad_cog", 0, 360, optional=True),
        source=source,
        is_synthetic=_boolean(row[idx["is_synthetic"]]),
    )


def load_ais_csv(path) -> tuple[list[AisRecord], AisLoadReport]:
    """Never raises for bad data: returns (good records, report with counts)."""
    path = Path(path)
    report = AisLoadReport()
    if not path.is_file():
        report.error = f"AIS file not found: {path.name}"
        return [], report
    report.file_found = True

    records: list[AisRecord] = []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as fh:  # utf-8-sig: Excel BOM
            reader = csv.reader(fh)
            header = next(reader, None)
            if header is None:
                report.error = "AIS file is empty (no header row)"
                return [], report
            cols = [h.strip().lower() for h in header]
            missing = [c for c in REQUIRED_COLUMNS if c not in cols]
            if missing:
                report.error = "AIS file is missing required column(s): " + ", ".join(missing)
                return [], report
            idx = {c: cols.index(c) for c in REQUIRED_COLUMNS}

            for row in reader:
                if not row or all(not cell.strip() for cell in row):
                    continue  # blank line: not a data row
                report.rows_total += 1
                if len(row) < len(cols):
                    report.skip(reader.line_num, "wrong_column_count")
                    continue
                try:
                    records.append(_parse_row(row, idx))
                except RowError as exc:
                    report.skip(reader.line_num, exc.reason)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        failed = AisLoadReport(file_found=True)
        failed.error = f"could not read AIS file ({type(exc).__name__})"
        return [], failed

    report.rows_loaded = len(records)
    if report.rows_skipped:
        log.warning(
            "AIS CSV %s: skipped %d of %d rows %s",
            path.name, report.rows_skipped, report.rows_total, report.skipped_by_reason,
        )
    return records, report