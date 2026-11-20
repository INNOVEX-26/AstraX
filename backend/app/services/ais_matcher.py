from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import asin, atan2, cos, degrees, radians, sin, sqrt
from typing import Optional

from app.config import MATCH_RADIUS_KM, MATCH_TIME_WINDOW_MIN
from app.services.ais_store import AisStore

AIS_MATCHED = "AIS_MATCHED"
UNMATCHED_CANDIDATE = "UNMATCHED_CANDIDATE"
AIS_DATA_UNAVAILABLE = "AIS_DATA_UNAVAILABLE"
AIS_STATUSES = (AIS_MATCHED, UNMATCHED_CANDIDATE, AIS_DATA_UNAVAILABLE)
EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dphi = p2 - p1
    dlmb = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(p1) * cos(p2) * sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(min(1.0, sqrt(a)))


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dl = radians(lon2 - lon1)
    y = sin(dl) * cos(p2)
    x = cos(p1) * sin(p2) - sin(p1) * cos(p2) * cos(dl)
    return (degrees(atan2(y, x)) + 360.0) % 360.0


def _angle_delta(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


@dataclass(frozen=True)
class MatchResult:
    status: str
    ais_source: Optional[str]
    ais_data_provenance: Optional[str]
    nearest_ais_distance_km: Optional[float]
    nearest_ais_timestamp_utc: Optional[datetime]
    reason: str
    candidate_count: int = 0
    nearest_ais_mmsi: Optional[str] = None
    interpolation_applied: bool = False
    interpolation_uncertainty_km: Optional[float] = None
    interpolation_method: Optional[str] = None


def _interpolated_tracks(store: AisStore, when: datetime, window_s: float):
    """Return only bracketed same-MMSI estimates with speed/course consistency."""
    by_vessel = {}
    for rec in store.records:
        by_vessel.setdefault(rec.mmsi, []).append(rec)
    for records in by_vessel.values():
        records.sort(key=lambda item: item.timestamp_utc)
        for before, after in zip(records, records[1:]):
            if not (before.timestamp_utc <= when <= after.timestamp_utc):
                continue
            left_s = (when - before.timestamp_utc).total_seconds()
            right_s = (after.timestamp_utc - when).total_seconds()
            gap_s = (after.timestamp_utc - before.timestamp_utc).total_seconds()
            if gap_s <= 0 or left_s > window_s or right_s > window_s:
                continue
            if before.sog_knots is None or after.sog_knots is None:
                continue
            fraction = left_s / gap_s
            observed_km = haversine_km(before.latitude, before.longitude, after.latitude, after.longitude)
            expected_km = ((before.sog_knots + after.sog_knots) / 2.0) * (gap_s / 3600.0) * 1.852
            if abs(observed_km - expected_km) > max(0.5, expected_km * 0.5):
                continue
            if before.cog_deg is not None and after.cog_deg is not None and observed_km > 0.1:
                bearing = _bearing_deg(before.latitude, before.longitude, after.latitude, after.longitude)
                if min(_angle_delta(bearing, before.cog_deg), _angle_delta(bearing, after.cog_deg)) > 60.0:
                    continue
            lon_delta = ((after.longitude - before.longitude + 180.0) % 360.0) - 180.0
            yield {
                "mmsi": before.mmsi,
                "latitude": before.latitude + (after.latitude - before.latitude) * fraction,
                "longitude": ((before.longitude + lon_delta * fraction + 180.0) % 360.0) - 180.0,
                "timestamp": when,
                "uncertainty_km": observed_km / 2.0,
                "source": before.source,
            }


def match_detection(
    latitude: float,
    longitude: float,
    when: Optional[datetime],
    store: AisStore,
    radius_km: float = MATCH_RADIUS_KM,
    time_window: timedelta = timedelta(minutes=MATCH_TIME_WINDOW_MIN),
) -> MatchResult:
    source, provenance = store.source_name, store.provenance
    if when is None or when.tzinfo is None:
        return MatchResult(
            AIS_DATA_UNAVAILABLE, source, provenance, None, None,
            "Acquisition time is unknown; time-based AIS matching was skipped.",
        )
    if not store.records or not store.coverage_applies(latitude, longitude, when):
        reason = "; ".join(store.warnings) or "Usable AIS records and applicable declared coverage are required."
        return MatchResult(AIS_DATA_UNAVAILABLE, source, provenance, None, None, reason)

    when = when.astimezone(timezone.utc)
    window_s = time_window.total_seconds()
    candidates = []
    for rec in store.records:
        dt = abs((rec.timestamp_utc - when).total_seconds())
        if dt <= window_s:
            candidates.append({
                "mmsi": rec.mmsi, "latitude": rec.latitude, "longitude": rec.longitude,
                "timestamp": rec.timestamp_utc, "dt": dt, "uncertainty_km": None,
                "source": rec.source, "interpolated": False,
            })
    for track in _interpolated_tracks(store, when, window_s):
        track.update({"dt": 0.0, "interpolated": True})
        candidates.append(track)

    if not candidates:
        return MatchResult(
            UNMATCHED_CANDIDATE, source, provenance, None, None,
            "No AIS observations were available within the configured time window inside declared coverage.",
        )

    for candidate in candidates:
        candidate["distance"] = haversine_km(
            latitude, longitude, candidate["latitude"], candidate["longitude"]
        )
    candidates.sort(key=lambda c: (c["distance"], c["dt"]))
    best = candidates[0]
    matched = best["distance"] <= radius_km
    status = AIS_MATCHED if matched else UNMATCHED_CANDIDATE
    if matched and best["interpolated"]:
        reason = (
            "Matched an interpolated AIS track position from same-vessel observations bracketing acquisition; "
            f"endpoint half-span uncertainty metric {best['uncertainty_km']:.3f} km (not a confidence bound)."
        )
    elif matched:
        reason = f"Matched a timestamped AIS observation {best['distance']:.3f} km away."
    else:
        reason = f"Nearest usable AIS observation was {best['distance']:.3f} km away, beyond the configured radius."
    if len(candidates) > 1:
        reason += f" {len(candidates)} possible AIS positions were evaluated."
    return MatchResult(
        status, source, provenance, round(best["distance"], 3), best["timestamp"], reason,
        candidate_count=len(candidates), nearest_ais_mmsi=best["mmsi"],
        interpolation_applied=best["interpolated"],
        interpolation_uncertainty_km=best["uncertainty_km"],
        interpolation_method="bracketed_linear_same_mmsi" if best["interpolated"] else None,
    )
