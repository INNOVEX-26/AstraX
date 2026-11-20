"""Scene-aware 50 km ROI planning for Sentinel-1 GRD products."""
from __future__ import annotations

import json
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from pyproj import CRS, Transformer
import rasterio

from .geo import geographic_center, local_utm_crs


ROI_SIZE_M = 50_000.0
ROI_HALF_M = ROI_SIZE_M / 2
ROI_RESOLUTION_M = 10.0


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _node_text(parent: ET.Element, name: str) -> str | None:
    node = next((item for item in parent.iter() if _local(item.tag) == name), None)
    return node.text.strip() if node is not None and node.text else None


class _DirectoryArchive:
    """Small SAFE-directory adapter matching the read-only ZipFile operations used here."""

    def __init__(self, root: Path):
        self.root = root
        self.prefix = root.name + "/"
        self._members = {
            self.prefix + path.relative_to(root).as_posix(): path
            for path in root.rglob("*") if path.is_file()
        }

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def namelist(self):
        return list(self._members)

    def read(self, name: str):
        try:
            return self._members[name].read_bytes()
        except KeyError as exc:
            raise KeyError(f"SAFE member not found: {name}") from exc

    def infolist(self):
        entries = []
        for name, path in self._members.items():
            entry = zipfile.ZipInfo(name)
            entry.file_size = path.stat().st_size
            entries.append(entry)
        return entries


def _parse_coordinates(text: str) -> list[tuple[float, float]]:
    values = [float(value) for value in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", text)]
    if len(values) < 6 or len(values) % 2:
        raise ValueError("SAFE manifest footprint coordinates are malformed")
    return list(zip(values[0::2], values[1::2]))


def _area(ring: Sequence[tuple[float, float]]) -> float:
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def _convex_hull(points: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    pts = sorted(set(points))
    if len(pts) < 3:
        raise ValueError("Scene geolocation has fewer than three unique footprint points")

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for point in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _line_intersection(a, direction_a, b, direction_b):
    cross = direction_a[0] * direction_b[1] - direction_a[1] * direction_b[0]
    if abs(cross) < 1e-12:
        return None
    delta = (b[0] - a[0], b[1] - a[1])
    t = (delta[0] * direction_b[1] - delta[1] * direction_b[0]) / cross
    return (a[0] + t * direction_a[0], a[1] + t * direction_a[1])


def _inset_convex(ring: Sequence[tuple[float, float]], distance: float) -> list[tuple[float, float]]:
    polygon = list(ring)
    if _area(polygon) < 0:
        polygon.reverse()
    shifted = []
    directions = []
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length == 0:
            raise ValueError("Scene footprint contains duplicate boundary points")
        shifted.append((a[0] - dy / length * distance, a[1] + dx / length * distance))
        directions.append((dx, dy))
    result = []
    for i in range(len(polygon)):
        prev = (i - 1) % len(polygon)
        point = _line_intersection(shifted[prev], directions[prev], shifted[i], directions[i])
        if point is None:
            raise ValueError("Unable to calculate the 50 km ROI fit area for this scene")
        result.append(point)
    if abs(_area(result)) < 1:
        return []
    return result


def _clip_convex(subject: Sequence[tuple[float, float]], clip: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    output = list(subject)
    clip_ring = list(clip)
    if _area(clip_ring) < 0:
        clip_ring.reverse()
    for a, b in zip(clip_ring, clip_ring[1:] + clip_ring[:1]):
        source = output
        output = []
        if not source:
            break

        def side(p):
            return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

        previous = source[-1]
        previous_inside = side(previous) >= -1e-7
        for current in source:
            current_inside = side(current) >= -1e-7
            if current_inside != previous_inside:
                dx, dy = current[0] - previous[0], current[1] - previous[1]
                ex, ey = b[0] - a[0], b[1] - a[1]
                denominator = dx * ey - dy * ex
                if abs(denominator) > 1e-12:
                    t = ((a[0] - previous[0]) * ey - (a[1] - previous[1]) * ex) / denominator
                    output.append((previous[0] + t * dx, previous[1] + t * dy))
            if current_inside:
                output.append(current)
            previous, previous_inside = current, current_inside
    return output


def _orientation(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a, b, c, d) -> bool:
    o1, o2, o3, o4 = _orientation(a, b, c), _orientation(a, b, d), _orientation(c, d, a), _orientation(c, d, b)
    return ((o1 > 1e-12 and o2 < -1e-12) or (o1 < -1e-12 and o2 > 1e-12)) and ((o3 > 1e-12 and o4 < -1e-12) or (o3 < -1e-12 and o4 > 1e-12))


def _validate_geojson_ring(coordinates: Any) -> list[tuple[float, float]]:
    if not isinstance(coordinates, list) or len(coordinates) != 1 or not isinstance(coordinates[0], list):
        raise ValueError("GeoJSON ROI must be a Polygon with one exterior ring and no holes")
    raw = coordinates[0]
    if len(raw) < 5 or raw[0] != raw[-1]:
        raise ValueError("GeoJSON polygon ring must contain at least four vertices and be closed")
    ring: list[tuple[float, float]] = []
    for position in raw:
        if not isinstance(position, (list, tuple)) or len(position) < 2:
            raise ValueError("GeoJSON positions must contain longitude and latitude")
        lon, lat = float(position[0]), float(position[1])
        if not math.isfinite(lon) or not math.isfinite(lat) or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("GeoJSON ROI contains invalid WGS84 coordinates")
        if len(position) > 2 and not math.isfinite(float(position[2])):
            raise ValueError("GeoJSON ROI contains a non-finite coordinate")
        ring.append((lon, lat))
    if len(set(ring[:-1])) != len(ring) - 1:
        raise ValueError("GeoJSON ROI contains repeated vertices")
    edges = list(zip(ring[:-1], ring[1:]))
    for i, first in enumerate(edges):
        for j in range(i + 1, len(edges)):
            if j in {i, i + 1} or (i == 0 and j == len(edges) - 1):
                continue
            if _segments_intersect(*first, *edges[j]):
                raise ValueError("GeoJSON ROI polygon is self-intersecting")
    if abs(_area(ring[:-1])) < 1e-14:
        raise ValueError("GeoJSON ROI polygon has zero area")
    return ring[:-1]


@dataclass(frozen=True)
class SceneInfo:
    path: str
    product_name: str
    mission: str
    manifest_footprint_wgs84: tuple[tuple[float, float], ...]
    footprint_wgs84: tuple[tuple[float, float], ...]
    geolocation_point_count: int
    polarizations: tuple[str, ...]
    measurements: tuple[dict[str, Any], ...]
    image_dimensions: dict[str, tuple[int, int]]
    quicklook_corners_wgs84: tuple[tuple[float, float], ...] = ()
    quicklook_png: bytes | None = None
    source_crs: str = "WGS 84 longitude/latitude (EPSG:4326 geolocation tie points; source raster is in SAR range/azimuth coordinates)"

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        coords = self.footprint_wgs84
        return min(p[0] for p in coords), min(p[1] for p in coords), max(p[0] for p in coords), max(p[1] for p in coords)


def inspect_sentinel_scene(path: str | Path) -> SceneInfo:
    source = Path(path).expanduser().resolve()
    if source.is_dir() and source.suffix.lower() == ".safe":
        archive_factory = lambda: _DirectoryArchive(source)
    elif source.is_file() and source.suffix.lower() == ".zip":
        archive_factory = lambda: zipfile.ZipFile(source)
    else:
        raise ValueError("Scene inspection requires a Sentinel-1 SAFE directory or SAFE ZIP")
    try:
        with archive_factory() as archive:
            names = archive.namelist()
            manifest_name = next((n for n in names if n.lower().endswith(".safe/manifest.safe")), None)
            if manifest_name is None:
                raise ValueError("Sentinel-1 ZIP is missing manifest.safe")
            root = ET.fromstring(archive.read(manifest_name))
            coords_node = next((node for node in root.iter() if _local(node.tag) == "coordinates"), None)
            if coords_node is None or not coords_node.text:
                raise ValueError("SAFE manifest does not contain a scene footprint")
            # This SAFE manifest declares EPSG:4326 in latitude/longitude axis order.
            # The annotation geolocationGridPoint fields below are explicit lon/lat values.
            manifest_latlon = _parse_coordinates(coords_node.text)
            manifest_footprint = [(second, first) for first, second in manifest_latlon]
            refs = []
            for element in root.iter():
                if _local(element.tag) == "dataObject":
                    href = next((n.attrib.get("href") for n in element.iter() if _local(n.tag) == "fileLocation"), None)
                    if href and "measurement/" in href.lower():
                        refs.append(href.lstrip("./"))

            annotation_names = [
                name for name in names
                if re.search(r"/annotation/s1[a-z0-9]-iw-grd-", name.lower()) and name.lower().endswith(".xml")
            ]
            by_pol: dict[str, tuple[ET.Element, str]] = {}
            for name in annotation_names:
                match = re.search(r"grd-(vv|vh|hh|hv)-", name, re.IGNORECASE)
                if match:
                    by_pol[match.group(1).upper()] = (ET.fromstring(archive.read(name)), name)
            if not by_pol:
                raise ValueError("SAFE annotation XML has no supported Sentinel-1 IW GRD polarization grids")
            overlay_entry = next((n for n in names if n.lower().endswith("/preview/map-overlay.kml")), None)
            quicklook_entry = next((n for n in names if n.lower().endswith("/preview/quick-look.png")), None)
            quicklook_corners: list[tuple[float, float]] = []
            if overlay_entry:
                overlay = ET.fromstring(archive.read(overlay_entry))
                kml_coords = next((node for node in overlay.iter() if _local(node.tag) == "coordinates"), None)
                if kml_coords is not None and kml_coords.text:
                    values = [float(value) for value in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", kml_coords.text)]
                    if len(values) == 8:
                        quicklook_corners = list(zip(values[0::2], values[1::2]))
            quicklook_png = archive.read(quicklook_entry) if quicklook_entry else None
            points: list[tuple[float, float]] = []
            geolocation_count = 0
            dims: dict[str, tuple[int, int]] = {}
            reference_polarization = "VV" if "VV" in by_pol else sorted(by_pol)[0]
            for pol, (doc, annotation_path) in by_pol.items():
                image_info = next((node for node in doc.iter() if _local(node.tag) == "imageInformation"), None)
                if image_info is not None:
                    lines = _node_text(image_info, "numberOfLines")
                    samples = _node_text(image_info, "numberOfSamples")
                    if lines and samples:
                        dims[pol] = (int(samples), int(lines))
                for node in doc.iter():
                    if _local(node.tag) != "geolocationGridPoint":
                        continue
                    lat, lon = _node_text(node, "latitude"), _node_text(node, "longitude")
                    if lat is not None and lon is not None:
                        point = (float(lon), float(lat))
                        if pol == reference_polarization:
                            points.append(point)
                        geolocation_count += 1 if pol == reference_polarization else 0
            footprint = _convex_hull(points)
            measurements = []
            for pol in sorted(by_pol):
                annotation = by_pol[pol][0]
                match = next((r for r in refs if re.search(rf"-{pol.lower()}-[^/]+\.tiff?$", r, re.IGNORECASE)), None)
                entries = [entry for entry in archive.infolist()
                           if match and entry.filename.lower().endswith(match.lower())]
                measurement_meta: dict[str, Any] = {}
                if entries:
                    if source.is_dir():
                        measurement_path = source.joinpath(*Path(entries[0].filename).parts[1:])
                    else:
                        measurement_path = f"/vsizip/{source.as_posix()}/{entries[0].filename}"
                    try:
                        with rasterio.open(measurement_path) as dataset:
                            measurement_meta = {"measurement_width": dataset.width, "measurement_height": dataset.height,
                                                "measurement_bands": dataset.count, "measurement_dtype": dataset.dtypes[0],
                                                "measurement_internal_crs": dataset.crs.to_string() if dataset.crs else None,
                                                "measurement_internal_transform": list(dataset.transform)[:6] if dataset.crs else None}
                    except Exception as exc:
                        raise ValueError(f"Unable to read {pol} measurement TIFF metadata from SAFE source: {exc}") from exc
                measurements.append({"polarization": pol, "annotation_xml": by_pol[pol][1],
                                     "measurement_member": entries[0].filename if entries else None,
                                     "measurement_size_bytes": entries[0].file_size if entries else None,
                                     "image_dimensions_samples_lines": list(dims[pol]) if pol in dims else None,
                                     "product_pixel_value_type": _node_text(annotation, "pixelValueType"),
                                     **measurement_meta})
    except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ValueError(f"Unable to inspect Sentinel-1 SAFE product: {exc}") from exc
    return SceneInfo(str(source), source.stem.removesuffix(".SAFE"), source.name.split("_")[0].upper(),
                     tuple(manifest_footprint), tuple(footprint), geolocation_count,
                     tuple(sorted(by_pol)), tuple(measurements), dims, tuple(quicklook_corners), quicklook_png)


def _utm_crs(longitude: float, latitude: float) -> CRS:
    try:
        return local_utm_crs(longitude, latitude)
    except ValueError as exc:
        raise ValueError(f"ROI centre cannot use automatic local UTM: {exc}") from exc


def _transform_ring(ring: Sequence[tuple[float, float]], transformer: Transformer) -> list[tuple[float, float]]:
    try:
        transformed = [transformer.transform(lon, lat, errcheck=True) for lon, lat in ring]
    except Exception as exc:
        raise ValueError(f"ROI coordinate transformation failed: {exc}") from exc
    if any(not math.isfinite(x) or not math.isfinite(y) for x, y in transformed):
        raise ValueError("ROI coordinate transformation produced non-finite coordinates")
    return [(float(x), float(y)) for x, y in transformed]


@dataclass(frozen=True)
class ROIPlan:
    projected_crs: str
    ring_wgs84: tuple[tuple[float, float], ...]
    ring_projected: tuple[tuple[float, float], ...]
    center_projected: tuple[float, float]
    area_m2: float
    width_m: float
    height_m: float
    intersection_area_m2: float
    intersection_fraction: float
    early_subset_ring_wgs84: tuple[tuple[float, float], ...]
    selection_type: str = "center"
    input_center_wgs84: tuple[float, float] | None = None

    def geojson(self) -> dict[str, Any]:
        coordinates = [list(point) for point in self.ring_wgs84]
        coordinates.append(coordinates[0])
        return {"type": "Feature", "properties": {"name": "AstraX 50 km coastal ROI", "size_m": ROI_SIZE_M,
                 "area_m2": self.area_m2, "projected_crs": self.projected_crs},
                "geometry": {"type": "Polygon", "coordinates": [coordinates]}}

    def wkt(self, *, early: bool = False) -> str:
        ring = self.early_subset_ring_wgs84 if early else self.ring_wgs84
        coords = list(ring) + [ring[0]]
        return "POLYGON((" + ", ".join(f"{lon:.12f} {lat:.12f}" for lon, lat in coords) + "))"

    def to_dict(self) -> dict[str, Any]:
        return {"selection_type": self.selection_type,
                "input_center_wgs84": list(self.input_center_wgs84) if self.input_center_wgs84 else None,
                "size_m": ROI_SIZE_M,
                "resolution_m": ROI_RESOLUTION_M, "polarizations": ["VV", "VH"],
                "projected_crs": self.projected_crs, "center_projected_m": list(self.center_projected),
                "dimensions_m": {"width": self.width_m, "height": self.height_m},
                "area_m2": self.area_m2, "scene_intersection_area_m2": self.intersection_area_m2,
                "scene_intersection_fraction": self.intersection_fraction,
                "early_subset_margin_m": 12_500.0}


def plan_roi(scene: SceneInfo, *, center: Sequence[float] | None = None,
             geojson: dict[str, Any] | str | Path | None = None) -> ROIPlan:
    if (center is None) == (geojson is None):
        raise ValueError("Provide exactly one ROI definition: a WGS84 centre point or GeoJSON polygon")
    if center is not None:
        if len(center) != 2:
            raise ValueError("ROI centre must be longitude and latitude")
        lon, lat = float(center[0]), float(center[1])
        crs = _utm_crs(lon, lat)
        to_projected = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        cx, cy = to_projected.transform(lon, lat, errcheck=True)
        projected = [(cx - ROI_HALF_M, cy - ROI_HALF_M), (cx + ROI_HALF_M, cy - ROI_HALF_M),
                     (cx + ROI_HALF_M, cy + ROI_HALF_M), (cx - ROI_HALF_M, cy + ROI_HALF_M)]
    else:
        if isinstance(geojson, (str, Path)):
            try:
                geojson = json.loads(Path(geojson).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Unable to read ROI GeoJSON: {exc}") from exc
        if not isinstance(geojson, dict):
            raise ValueError("ROI GeoJSON must be an object")
        crs_value = geojson.get("crs")
        if crs_value is not None:
            crs_name = str(crs_value.get("properties", {}).get("name", "")) if isinstance(crs_value, dict) else ""
            try:
                if CRS.from_user_input(crs_name).to_epsg() != 4326:
                    raise ValueError("ROI GeoJSON must use WGS84/EPSG:4326 coordinates")
            except Exception as exc:
                if isinstance(exc, ValueError) and "must use WGS84" in str(exc):
                    raise
                raise ValueError("ROI GeoJSON CRS is invalid; expected WGS84/EPSG:4326") from exc
        geometry = geojson.get("geometry") if geojson.get("type") == "Feature" else geojson
        if not isinstance(geometry, dict) or geometry.get("type") != "Polygon":
            raise ValueError("ROI GeoJSON geometry must be a Polygon")
        ring = _validate_geojson_ring(geometry.get("coordinates"))
        # Choose the local UTM zone from the polygon's geographic centroid.
        lon = sum(p[0] for p in ring) / len(ring)
        lat = sum(p[1] for p in ring) / len(ring)
        crs = _utm_crs(lon, lat)
        projected = _transform_ring(ring, Transformer.from_crs("EPSG:4326", crs, always_xy=True))
        if len(projected) != 4:
            raise ValueError("GeoJSON ROI must be a four-sided 50 km × 50 km square")
        xs, ys = sorted({round(p[0], 3) for p in projected}), sorted({round(p[1], 3) for p in projected})
        if len(xs) != 2 or len(ys) != 2:
            raise ValueError("GeoJSON ROI must be square and aligned to its local metric CRS axes")
        width, height = xs[-1] - xs[0], ys[-1] - ys[0]
        tol = ROI_SIZE_M * 0.001
        if abs(width - ROI_SIZE_M) > tol or abs(height - ROI_SIZE_M) > tol:
            raise ValueError(f"GeoJSON ROI must measure 50,000 m × 50,000 m in {crs.to_string()}; observed {width:.1f} m × {height:.1f} m")
        cx, cy = (xs[0] + xs[-1]) / 2, (ys[0] + ys[-1]) / 2
        projected = [(xs[0], ys[0]), (xs[-1], ys[0]), (xs[-1], ys[-1]), (xs[0], ys[-1])]

    if not all(math.isfinite(v) for p in projected for v in p):
        raise ValueError("ROI coordinates are not finite after metric projection")
    to_wgs84 = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    ring_wgs84 = _transform_ring(projected, to_wgs84)
    to_scene_crs = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    scene_projected = _transform_ring(scene.footprint_wgs84, to_scene_crs)
    manifest_projected = _transform_ring(scene.manifest_footprint_wgs84, to_scene_crs)
    scene_projected = _clip_convex(scene_projected, manifest_projected)
    if len(scene_projected) < 3 or abs(_area(scene_projected)) <= 0:
        raise ValueError("SAFE manifest and source geolocation grids do not define an intersecting scene footprint")
    if _area(scene_projected) < 0:
        scene_projected.reverse()
    clipped = _clip_convex(projected, scene_projected)
    intersection = abs(_area(clipped)) if len(clipped) >= 3 else 0.0
    roi_area = abs(_area(projected))
    fraction = min(1.0, intersection / roi_area) if roi_area else 0
    if intersection < roi_area * (1 - 1e-8):
        raise ValueError(f"ROI is not fully inside the Sentinel-1 scene footprint: intersection is {intersection/1e6:.3f} km² of {roi_area/1e6:.3f} km² ({fraction:.1%}); select another centre or polygon")

    margin = 12_500.0
    early_projected = [(cx - ROI_HALF_M - margin, cy - ROI_HALF_M - margin),
                       (cx + ROI_HALF_M + margin, cy - ROI_HALF_M - margin),
                       (cx + ROI_HALF_M + margin, cy + ROI_HALF_M + margin),
                       (cx - ROI_HALF_M - margin, cy + ROI_HALF_M + margin)]
    early_wgs84 = _transform_ring(early_projected, to_wgs84)
    return ROIPlan(crs.to_string(), tuple(ring_wgs84), tuple(projected), (cx, cy), roi_area,
                   math.hypot(projected[1][0] - projected[0][0], projected[1][1] - projected[0][1]),
                   math.hypot(projected[2][0] - projected[1][0], projected[2][1] - projected[1][1]),
                   intersection, fraction, tuple(early_wgs84), "center" if center is not None else "geojson",
                   (float(center[0]), float(center[1])) if center is not None else None)


def _bounds(coords: Sequence[tuple[float, float]]) -> tuple[float, float, float, float]:
    return min(p[0] for p in coords), min(p[1] for p in coords), max(p[0] for p in coords), max(p[1] for p in coords)


def write_scene_footprint_report(scene: SceneInfo, output_dir: str | Path) -> dict[str, str]:
    """Write metadata JSON, footprint GeoJSON, a small SVG map and readable report."""
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    scene_ring = list(scene.footprint_wgs84)
    scene_ring.append(scene_ring[0])
    manifest_ring = list(scene.manifest_footprint_wgs84)
    manifest_ring.append(manifest_ring[0])
    center_lon, center_lat = geographic_center(scene.footprint_wgs84)
    fit_area_crs = local_utm_crs(center_lon, center_lat)
    fit_area_crs_name = fit_area_crs.to_string()
    report_transformer = Transformer.from_crs("EPSG:4326", fit_area_crs, always_xy=True)
    scene_projected = _transform_ring(scene.footprint_wgs84, report_transformer)
    manifest_projected = _transform_ring(scene.manifest_footprint_wgs84, report_transformer)
    scene_projected = _clip_convex(scene_projected, manifest_projected)
    feasible_projected = _inset_convex(scene_projected, ROI_HALF_M)
    feasible_wgs84 = _transform_ring(feasible_projected, Transformer.from_crs(fit_area_crs, "EPSG:4326", always_xy=True)) if feasible_projected else []
    west, south, east, north = scene.bounds
    fit_bounds = _bounds(feasible_wgs84) if feasible_wgs84 else None
    metadata = {
        "source_zip": scene.path, "product_name": scene.product_name, "mission": scene.mission,
        "safe_manifest_footprint_wgs84": manifest_ring, "geolocation_grid_convex_hull_wgs84": scene_ring,
        "geolocation_grid_point_count": scene.geolocation_point_count,
        "source_geolocation": scene.source_crs, "source_map_crs": None,
        "geolocation_bounds_wgs84": {"west": west, "south": south, "east": east, "north": north},
        "polarizations": list(scene.polarizations), "measurements": list(scene.measurements),
        "safe_quicklook_geolocation_corners_wgs84": [list(p) for p in scene.quicklook_corners_wgs84],
        "fit_area_crs": fit_area_crs_name, "fit_area_definition": "Scene footprint inset by 25 km in the local UTM zone at the geolocation-footprint centre; centers whose axis-aligned 50 km square can fit entirely inside the footprint",
        "roi_center_fit_area_wgs84": feasible_wgs84, "roi_size_m": ROI_SIZE_M,
        "roi_center_fit_area_bounds_wgs84_approximate": ({"west": fit_bounds[0], "south": fit_bounds[1],
            "east": fit_bounds[2], "north": fit_bounds[3]} if fit_bounds else None),
    }
    (out / "scene_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    features = [{"type": "Feature", "properties": {"name": "Sentinel-1D SAFE manifest footprint", "geometry_source": "manifest.safe"},
                 "geometry": {"type": "Polygon", "coordinates": [manifest_ring]},
                 }, {"type": "Feature", "properties": {"name": "50 km ROI centre fit area", "crs_used_for_inset": fit_area_crs_name},
                 "geometry": {"type": "Polygon", "coordinates": [[*feasible_wgs84, feasible_wgs84[0]]] if feasible_wgs84 else None}}]
    (out / "scene_footprint.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}, indent=2) + "\n", encoding="utf-8")
    svg = _footprint_svg(scene_ring, feasible_wgs84)
    (out / "scene_footprint.svg").write_text(svg, encoding="utf-8")
    preview_path = out / "scene_footprint_preview.png"
    if scene.quicklook_png and len(scene.quicklook_corners_wgs84) == 4:
        _write_geolocated_quicklook(scene, feasible_wgs84, preview_path)
        (out / "safe_quicklook.png").write_bytes(scene.quicklook_png)
    full_pixels_per_polarization = max((item.get("measurement_width", 0) * item.get("measurement_height", 0)
                                        for item in scene.measurements), default=0)
    full_two_pol_pixels = full_pixels_per_polarization * 2
    roi_pixels = int(ROI_SIZE_M / ROI_RESOLUTION_M) ** 2
    roi_sample_ratio = (2 * roi_pixels / full_two_pol_pixels) if full_two_pol_pixels else 0.0
    source_measurement_bytes = sum(item.get("measurement_size_bytes", 0) or 0 for item in scene.measurements)
    estimated_roi_float32_bytes = roi_pixels * 2 * 4
    fit_summary = (f"Its approximate bounds are {fit_bounds[0]:.3f}°–{fit_bounds[2]:.3f}°E, {fit_bounds[1]:.3f}°–{fit_bounds[3]:.3f}°N; use the irregular polygon in the map/GeoJSON rather than this bounding box."
                   if fit_bounds else "No full 50 km square fits inside this scene.")
    report = [f"# Sentinel-1D scene footprint: {scene.product_name}", "",
              f"- Source: `{scene.path}`", f"- Geographic bounds (WGS84): west {west:.6f}°, south {south:.6f}°, east {east:.6f}°, north {north:.6f}°",
              f"- Footprint: SAFE manifest quadrilateral and convex hull of {scene.geolocation_point_count} VV geolocation tie points.",
              f"- Source geometry: SAR range/azimuth grid geolocated by WGS84 tie points; no projected source CRS is stored for the GRD measurements.",
              f"- Available measurements: {', '.join(scene.polarizations)}. Metadata: `scene_metadata.json`.",
              f"- A 50 km × 50 km square fits at every centre in the shaded inset area of `scene_footprint_preview.png` ({fit_area_crs_name}). {fit_summary} The inset is the footprint contracted by 25 km, not a selected ROI.",
              "- The SAFE quick-look shows the coastal/ocean portion at the scene's eastern side, adjoining the southeast India coast and Bay of Bengal; the green inset shows where any full 50 km square can fit. It is possible for the coast-crossing band and inset to overlap, but the actual ROI still needs full-geometry validation.",
              f"- The source measurement grids are {scene.image_dimensions.get('VV', (0, 0))[0]:,} × {scene.image_dimensions.get('VV', (0, 0))[1]:,} samples per polarization; {full_pixels_per_polarization:,} per polarization, both VV and VH available.",
              f"- A 50 km × 50 km ROI at 10 m is about 5,000 × 5,000 = {roi_pixels:,} pixels per polarization ({2 * roi_pixels:,} for VV+VH), approximately {100 * roi_sample_ratio:.1f}% of the two full measurement grids. This is a pixel-count estimate; terrain-correction alignment may change dimensions slightly.",
              f"- The two source measurement TIFFs occupy {source_measurement_bytes:,} bytes. Two output Float32 bands over the ROI would be about {estimated_roi_float32_bytes:,} uncompressed bytes before TIFF overhead/compression; this is a format-based estimate, not a measured product size.",
              "- No SNAP processing was started.", ""]
    (out / "scene_footprint_report.md").write_text("\n".join(report), encoding="utf-8")
    outputs = ["scene_metadata.json", "scene_footprint.geojson", "scene_footprint.svg", "scene_footprint_report.md"]
    if preview_path.is_file():
        outputs.extend(("scene_footprint_preview.png", "safe_quicklook.png"))
    return {name: str(out / name) for name in outputs}


def _write_geolocated_quicklook(scene: SceneInfo, feasible: Sequence[tuple[float, float]], path: Path) -> None:
    """Overlay the eligible centre area on the SAFE quick-look using its KML corner geolocation."""
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(BytesIO(scene.quicklook_png or b"")).convert("RGBA")
    width, height = image.size
    # KML gx:LatLonQuad is ordered lower-left, lower-right, upper-right, upper-left.
    p00, p10, p11, p01 = (scene.quicklook_corners_wgs84[3], scene.quicklook_corners_wgs84[2],
                          scene.quicklook_corners_wgs84[1], scene.quicklook_corners_wgs84[0])
    def pixel(lonlat):
        lon, lat = lonlat
        u = v = 0.5
        ax, ay = p10[0] - p00[0], p10[1] - p00[1]
        bx, by = p01[0] - p00[0], p01[1] - p00[1]
        cx = p11[0] - p10[0] - p01[0] + p00[0]
        cy = p11[1] - p10[1] - p01[1] + p00[1]
        for _ in range(15):
            fx = p00[0] + u * ax + v * bx + u * v * cx - lon
            fy = p00[1] + u * ay + v * by + u * v * cy - lat
            j11, j12 = ax + v * cx, bx + u * cx
            j21, j22 = ay + v * cy, by + u * cy
            determinant = j11 * j22 - j12 * j21
            if abs(determinant) < 1e-14:
                break
            du = (fx * j22 - fy * j12) / determinant
            dv = (fy * j11 - fx * j21) / determinant
            u -= du
            v -= dv
            if abs(du) + abs(dv) < 1e-11:
                break
        return (u * width, (1 - v) * height)

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw_overlay = ImageDraw.Draw(overlay)
    if feasible:
        draw_overlay.polygon([pixel(point) for point in feasible], fill=(61, 214, 139, 100), outline=(15, 105, 65, 240), width=3)
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)
    outline = [pixel(point) for point in (p00, p10, p11, p01, p00)]
    draw.line(outline, fill=(255, 255, 255, 240), width=2)
    banner_h = 56
    draw.rectangle((0, 0, width, banner_h), fill=(0, 0, 0, 185))
    try:
        font = ImageFont.truetype("arial.ttf", 11)
    except OSError:
        font = ImageFont.load_default()
    draw.text((8, 7), "Sentinel-1D SAFE quick-look | green: full 50 km square fits", fill="white", font=font)
    draw.text((8, 27), "Coastal/ocean band lies at scene east; no ROI selected", fill="white", font=font)
    image.convert("RGB").save(path, format="PNG", optimize=True)


def _footprint_svg(scene: Sequence[tuple[float, float]], feasible: Sequence[tuple[float, float]]) -> str:
    all_points = list(scene) + list(feasible)
    west, south, east, north = _bounds(all_points)
    width, height, pad = 1000, 720, 55
    sx, sy = (width - 2 * pad) / max(east - west, 1e-9), (height - 2 * pad) / max(north - south, 1e-9)
    scale = min(sx, sy)
    def xy(point):
        return f"{pad + (point[0]-west)*scale:.1f},{height-pad-(point[1]-south)*scale:.1f}"
    def poly(points):
        return " ".join(xy(p) for p in points)
    scene_closed = list(scene) + [scene[0]]
    feasible_poly = f'<polygon points="{poly(feasible)}" fill="#65b891" fill-opacity="0.55" stroke="#237a53" stroke-width="2"/>' if feasible else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            '<rect width="100%" height="100%" fill="#f5f8fb"/>'
            '<text x="55" y="32" font-family="sans-serif" font-size="20" font-weight="bold">Sentinel-1D SAFE footprint and eligible 50 km ROI centres</text>'
            '<rect x="70" y="55" width="18" height="12" fill="#65b891" fill-opacity="0.55" stroke="#237a53"/><text x="95" y="66" font-family="sans-serif" font-size="14">50 km square can fit entirely</text>'
            f'<polygon points="{poly(scene_closed)}" fill="#b9d9ef" stroke="#1f5d83" stroke-width="3"/>{feasible_poly}'
            f'<text x="55" y="{height-18}" font-family="sans-serif" font-size="13">WGS84: {west:.3f}° to {east:.3f}° longitude, {south:.3f}° to {north:.3f}° latitude. Shoreline not digitized.</text>'
            '</svg>')


def run_roi_preprocessing(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    center: Sequence[float] | None = None,
    geojson: dict[str, Any] | str | Path | None = None,
    gpt_path: str | Path | None = None,
    timeout_seconds: int = 7200,
    resource_config_path: str | Path | None = None,
    parallelism: int | None = None,
    tile_cache: str | None = None,
    clear_cache: bool | None = None,
) -> dict[str, Any]:
    """Prepare and run one selected, full-containment 50 km ROI product."""
    from .raster import inspect_raster, save_raster_report
    from .snap import run_snap_preprocessing

    scene = inspect_sentinel_scene(input_path)
    if not {"VV", "VH"}.issubset(scene.polarizations):
        raise ValueError(f"The selected scene does not contain both required VV and VH measurements: {scene.polarizations}")
    plan = plan_roi(scene, center=center, geojson=geojson)
    out = Path(output_dir).expanduser().resolve()
    if out.exists():
        raise FileExistsError(f"ROI output directory already exists; refusing to overwrite: {out}")
    out.mkdir(parents=True)
    raster_path = out / f"{scene.product_name}_ROI_50km_10m_VV_VH.tif"

    scene_data = {
        "source_zip": scene.path, "product_name": scene.product_name, "mission": scene.mission,
        "safe_manifest_footprint_wgs84": [list(p) for p in scene.manifest_footprint_wgs84],
        "geolocation_grid_hull_wgs84": [list(p) for p in scene.footprint_wgs84],
        "geolocation_point_count": scene.geolocation_point_count, "source_geolocation": scene.source_crs,
        "geographic_bounds_wgs84": dict(zip(("west", "south", "east", "north"), scene.bounds)),
        "polarizations": list(scene.polarizations), "measurements": list(scene.measurements),
        "image_dimensions_samples_lines": {key: list(value) for key, value in scene.image_dimensions.items()},
    }
    config = {"input_zip": scene.path, "roi": plan.to_dict(), "roi_geojson": "roi.geojson",
              "roi_selection": ({"mode": "center", "longitude": center[0], "latitude": center[1]}
                                if center is not None else {"mode": "geojson", "source": "roi.geojson"}),
              "polarizations": ["VV", "VH"], "resolution_m": ROI_RESOLUTION_M,
              "target_crs": plan.projected_crs, "output_raster": str(raster_path),
              "snap_resource_config_path": str(resource_config_path) if resource_config_path else None}
    (out / "scene_metadata.json").write_text(json.dumps(scene_data, indent=2) + "\n", encoding="utf-8")
    (out / "roi_config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    (out / "roi.geojson").write_text(json.dumps(plan.geojson(), indent=2) + "\n", encoding="utf-8")

    try:
        result = run_snap_preprocessing(
            input_path, raster_path, gpt_path=gpt_path, polarizations=("VV", "VH"),
            resolution_m=ROI_RESOLUTION_M, target_crs=plan.projected_crs,
            timeout_seconds=timeout_seconds, resource_config_path=resource_config_path,
            parallelism=parallelism, tile_cache=tile_cache, clear_cache=clear_cache,
            roi_wkt=plan.wkt(), roi_early_wkt=plan.wkt(early=True),
        )
        raster_info = inspect_raster(raster_path)
        save_raster_report(raster_info, out / "raster_inspection.json")
        status = {"completion_state": result.completion_state, "return_code": result.return_code,
                  "output_path": result.output_path, "graph_path": result.graph_path,
                  "log_path": result.log_path, "receipt_path": result.receipt_path,
                  "duration_seconds": result.duration_seconds, "resource_config": result.resource_config}
        (out / "process_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        return status
    except Exception as exc:
        receipt_path = raster_path.with_name(raster_path.name + ".processing.json")
        status = {"completion_state": "FAILED", "return_code": None, "error": str(exc),
                  "output_path": str(raster_path), "receipt_path": str(receipt_path) if receipt_path.exists() else None}
        if receipt_path.is_file():
            try:
                recorded = json.loads(receipt_path.read_text(encoding="utf-8"))
                status.update({key: recorded.get(key) for key in ("completion_state", "return_code", "graph_path", "log_path", "duration_seconds", "resource_config")})
            except (OSError, json.JSONDecodeError):
                pass
        (out / "process_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        raise
