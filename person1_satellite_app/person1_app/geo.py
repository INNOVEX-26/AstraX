from __future__ import annotations

import math
from collections.abc import Sequence

from pyproj import CRS


def local_utm_crs(longitude: float, latitude: float) -> CRS:
    """Return the UTM CRS at a WGS84 point, including Norway/Svalbard zone rules."""
    longitude, latitude = float(longitude), float(latitude)
    if not math.isfinite(longitude) or not math.isfinite(latitude):
        raise ValueError("longitude and latitude must be finite")
    if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
        raise ValueError("longitude/latitude are outside WGS84 bounds")
    if latitude < -80 or latitude >= 84:
        raise ValueError("automatic UTM is unavailable outside 80°S–84°N; supply a suitable projected CRS")

    if 56 <= latitude < 64 and 3 <= longitude < 12:
        zone = 32
    elif 72 <= latitude < 84 and 0 <= longitude < 42:
        zone = 31 + 2 * int(longitude // 9)
    else:
        zone = min(60, max(1, int(math.floor((longitude + 180) / 6)) + 1))
    return CRS.from_epsg((32600 if latitude >= 0 else 32700) + zone)


def geographic_center(points: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Calculate a stable ring center with longitudes wrapped across the date line."""
    if not points:
        raise ValueError("at least one geographic point is required")
    longitudes, latitudes = zip(*points)
    sin_sum = sum(math.sin(math.radians(float(value))) for value in longitudes)
    cos_sum = sum(math.cos(math.radians(float(value))) for value in longitudes)
    if math.hypot(sin_sum, cos_sum) < 1e-12:
        raise ValueError("scene longitudes do not define a unique geographic center")
    longitude = math.degrees(math.atan2(sin_sum, cos_sum))
    latitude = sum(float(value) for value in latitudes) / len(latitudes)
    return longitude, latitude
