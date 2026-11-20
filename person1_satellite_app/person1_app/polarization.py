"""Conservative association of VV and VH detector candidates.

The module records associations only. It never merges or replaces source candidates,
and an association must not be treated as independent detector corroboration.
"""

from __future__ import annotations

from math import asin, cos, isfinite, radians, sin, sqrt
from typing import Any, Mapping, Sequence

EARTH_RADIUS_M = 6_371_008.8
ASSOCIATION_VERSION = "1.0"


def _distance_m(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    lat1, lon1 = radians(float(a["latitude"])), radians(float(a["longitude"]))
    lat2, lon2 = radians(float(b["latitude"])), radians(float(b["longitude"]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(min(1.0, sqrt(h)))


def _geo_bounds(candidate: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    explicit = candidate.get("footprint_bbox")
    if isinstance(explicit, Mapping):
        try:
            bounds = (
                float(explicit["min_longitude"]), float(explicit["min_latitude"]),
                float(explicit["max_longitude"]), float(explicit["max_latitude"]),
            )
            if (any(not isfinite(value) for value in bounds)
                    or not (-180 <= bounds[0] <= bounds[2] <= 180)
                    or not (-90 <= bounds[1] <= bounds[3] <= 90)):
                return None
            return bounds
        except (KeyError, TypeError, ValueError):
            return None
    footprint = candidate.get("footprint_geojson")
    if isinstance(footprint, Mapping) and footprint.get("type") == "Polygon":
        try:
            points = footprint["coordinates"][0]
            lons, lats = zip(*((float(point[0]), float(point[1])) for point in points))
            bounds = min(lons), min(lats), max(lons), max(lats)
            if (any(not isfinite(value) for value in bounds)
                    or not (-180 <= bounds[0] <= bounds[2] <= 180)
                    or not (-90 <= bounds[1] <= bounds[3] <= 90)):
                return None
            return bounds
        except (KeyError, TypeError, ValueError, IndexError):
            return None
    return None


def _overlap(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    left, right = _geo_bounds(a), _geo_bounds(b)
    if left is None or right is None:
        return False
    return left[0] <= right[2] and right[0] <= left[2] and left[1] <= right[3] and right[1] <= left[3]


def _valid_center(candidate: Mapping[str, Any]) -> bool:
    try:
        latitude, longitude = float(candidate["latitude"]), float(candidate["longitude"])
    except (KeyError, TypeError, ValueError):
        return False
    return isfinite(latitude) and isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180


def compare_polarization_candidates(
    vv_candidates: Sequence[Mapping[str, Any]],
    vh_candidates: Sequence[Mapping[str, Any]],
    association_distance_m: float = 100.0,
) -> dict[str, Any]:
    """Associate VV/VH records by geographic footprint overlap or 100 m proximity.

    Inputs are copied into the output unchanged. Candidates without valid geographic
    centers cannot be associated by distance; valid footprints may still overlap.
    """
    if not isfinite(association_distance_m) or association_distance_m < 0:
        raise ValueError("association_distance_m must be non-negative")
    associations = []
    vv_linked: set[int] = set()
    vh_linked: set[int] = set()
    for vv_index, vv in enumerate(vv_candidates):
        for vh_index, vh in enumerate(vh_candidates):
            overlap = _overlap(vv, vh)
            distance = None
            if _valid_center(vv) and _valid_center(vh):
                try:
                    distance = _distance_m(vv, vh)
                except (TypeError, ValueError, KeyError):
                    distance = None
            close = distance is not None and distance <= association_distance_m
            if not (overlap or close):
                continue
            basis = "footprint_overlap_and_center_distance" if overlap and close else (
                "footprint_overlap" if overlap else "center_distance"
            )
            vv_id = str(vv.get("detection_id", f"VV-{vv_index + 1:06d}"))
            vh_id = str(vh.get("detection_id", f"VH-{vh_index + 1:06d}"))
            associations.append({
                "association_id": f"VV:{vv_id}|VH:{vh_id}",
                "vv_detection_id": vv_id,
                "vh_detection_id": vh_id,
                "basis": basis,
                "center_distance_m": round(distance, 3) if distance is not None else None,
                "vv_measurements": dict(vv.get("polarization_measurements", {})),
                "vh_measurements": dict(vh.get("polarization_measurements", {})),
                "source_candidates": {"vv": dict(vv), "vh": dict(vh)},
                "independent_corroboration": False,
            })
            vv_linked.add(vv_index)
            vh_linked.add(vh_index)
    vv_only = [dict(candidate) for index, candidate in enumerate(vv_candidates) if index not in vv_linked]
    vh_only = [dict(candidate) for index, candidate in enumerate(vh_candidates) if index not in vh_linked]
    return {
        "association_version": ASSOCIATION_VERSION,
        "association_distance_m": association_distance_m,
        "fusion_policy": "associations_preserve_source_records_and_do_not_award_corroboration",
        "associations": associations,
        "vv_only": vv_only,
        "vh_only": vh_only,
        "summary": {
            "vv_count": len(vv_candidates),
            "vh_count": len(vh_candidates),
            "associated_pairs": len(associations),
            "vv_only_count": len(vv_only),
            "vh_only_count": len(vh_only),
        },
    }
