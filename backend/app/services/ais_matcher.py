from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Optional

from app.config import MATCH_RADIUS_KM, MATCH_TIME_WINDOW_MIN
from app.services.ais_store import AisStore

AIS_MATCHED = "AIS_MATCHED"
UNMATCHED_CANDIDATE = "UNMATCHED_CANDIDATE"
AIS_DATA_UNAVAILABLE = "AIS_DATA_UNAVAILABLE"
AIS_STATUSES = (AIS_MATCHED, UNMATCHED_CANDIDATE, AIS_DATA_UNAVAILABLE)

EARTH_RADIUS_KM = 6371.0088  # mean Earth radius


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km. Works across the antimeridian."""
    p1, p2 = radians(lat1), radians(lat2)
    dphi = p2 - p1
    dlmb = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(p1) * cos(p2) * sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(min(1.0, sqrt(a)))


@dataclass(frozen=True)
class MatchResult:
    status: str
    ais_source: Optional[str]
    ais_data_provenance: Optional[str]
    nearest_ais_distance_km: Optional[float]
    nearest_ais_timestamp_utc: Optional[datetime]


def match_detection(
    latitude: float,
    longitude: float,
    when: datetime,
    store: AisStore,
    radius_km: float = MATCH_RADIUS_KM,
    time_window: timedelta = timedelta(minutes=MATCH_TIME_WINDOW_MIN),
) -> MatchResult:
    source, provenance = store.source_name, store.provenance

    # 1. No declared coverage here and then => we cannot say anything about AIS.
    if not store.coverage_applies(latitude, longitude, when):
        return MatchResult(AIS_DATA_UNAVAILABLE, source, provenance, None, None)

    # 2. Nearest AIS row among those inside the time window.
    when = when.astimezone(timezone.utc)
    window_s = time_window.total_seconds()
    best = None  # (distance_km, abs_time_diff_s, record)
    for rec in store.records:
        dt = abs((rec.timestamp_utc - when).total_seconds())
        if dt > window_s:
            continue  # stale (or future) row: never a match
        dist = haversine_km(latitude, longitude, rec.latitude, rec.longitude)
        if best is None or (dist, dt) < best[:2]:
            best = (dist, dt, rec)

    if best is None:
        return MatchResult(UNMATCHED_CANDIDATE, source, provenance, None, None)

    # 3. Nearest row too far away is not a match.
    dist, _, rec = best
    status = AIS_MATCHED if dist <= radius_km else UNMATCHED_CANDIDATE
    return MatchResult(status, source, provenance, round(dist, 3), rec.timestamp_utc)