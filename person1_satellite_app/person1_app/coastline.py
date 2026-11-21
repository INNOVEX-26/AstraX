"""GSHHG Level-1 land screening and detection annotation utilities."""
from __future__ import annotations

import json
import math
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, cast

import numpy as np
import rasterio
import shapefile
from pyproj import CRS, Transformer
from rasterio.features import rasterize
from rasterio.warp import transform_bounds
from shapely.geometry import GeometryCollection, box, shape as shapely_shape
from shapely.geometry.base import BaseGeometry
from shapely import transform as shapely_transform
from shapely.ops import unary_union


GSHHG_VERSION = "2.3.7"
GSHHG_SOURCE = "https://www.soest.hawaii.edu/pwessel/gshhg/gshhg-shp-2.3.7.zip"
GSHHG_ATTRIBUTION = "Global Self-consistent, Hierarchical, High-resolution Geography Database (GSHHG), version 2.3.7; documented 2017 release."
GSHHG_LICENSE = "GNU Lesser General Public License (LGPL); see the original GSHHG distribution for the license text and terms."
MASK_CLASSES = {"0": "OPEN_WATER", "1": "LAND", "2": "SHORELINE_ZONE", "255": "NODATA"}


def prepare_gshhg_dataset(data_dir: str | Path, download: bool = False) -> dict[str, Any]:
    """Validate a local GSHHG L1 shapefile, optionally downloading it on request."""
    root = Path(data_dir)
    if download:
        root.mkdir(parents=True, exist_ok=True)
        archive_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(prefix="gshhg-", suffix=".zip", dir=root, delete=False) as tmp:
                archive_path = Path(tmp.name)
                request = urllib.request.Request(GSHHG_SOURCE, headers={"User-Agent": "GarudaNetra/1.0"})
                with urllib.request.urlopen(request, timeout=90) as response, tmp:
                    if response.status < 200 or response.status >= 300:
                        raise RuntimeError(f"GSHHG download returned HTTP {response.status}")
                    while chunk := response.read(1024 * 1024):
                        tmp.write(chunk)
            if archive_path is None:
                raise RuntimeError("Unable to create temporary GSHHG archive")
            if archive_path.stat().st_size <= 0:
                raise RuntimeError("GSHHG download returned an empty archive")
            extract_gshhg_level1(archive_path, root)
        finally:
            if archive_path is not None:
                archive_path.unlink(missing_ok=True)
    shp_path = find_gshhg_level1(root)
    metadata_path = root / "GSHHG_DATASET_INFO.txt"
    if not metadata_path.exists():
        metadata_path.write_text(
            f"Source: {GSHHG_SOURCE}\nVersion: {GSHHG_VERSION}\nHierarchy: high-resolution (h), Level 1 land polygons only.\n"
            f"Attribution: {GSHHG_ATTRIBUTION}\nLicense: {GSHHG_LICENSE}\n",
            encoding="utf-8",
        )
    return {"shapefile": str(shp_path), "version": GSHHG_VERSION, "source": GSHHG_SOURCE,
            "attribution": GSHHG_ATTRIBUTION, "license": GSHHG_LICENSE, "downloaded": download}


def find_gshhg_level1(directory: str | Path) -> Path:
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"GSHHG dataset directory not found: {root}. Run prepare-gshhg --download.")
    candidates = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() == ".shp"
                  and p.stem.lower() == "gshhs_h_l1"]
    if not candidates:
        raise FileNotFoundError(f"High-resolution GSHHG Level-1 shapefile not found under {root}. Run prepare-gshhg --download.")
    return candidates[0]


def extract_gshhg_level1(archive_path: str | Path, destination: str | Path) -> Path:
    """Extract only the h/L1 shapefile files, rejecting unsafe archive paths."""
    dest = Path(destination)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                raise ValueError(f"Corrupt member in GSHHG ZIP archive: {corrupt_member}")
            for member in members:
                path = PurePosixPath(member.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
                    raise ValueError(f"Unsafe path in GSHHG ZIP: {member.filename}")
            shp_members = [m for m in members if PurePosixPath(m.filename).suffix.lower() == ".shp"
                           and PurePosixPath(m.filename).stem.lower() == "gshhs_h_l1"]
            if not shp_members:
                raise ValueError("GSHHG archive contains no high-resolution Level-1 GSHHS_h_L1 shapefile")
            selected = shp_members[0]
            parent = PurePosixPath(selected.filename).parent
            stem = PurePosixPath(selected.filename).stem.lower()
            components = {PurePosixPath(name).suffix.lower(): info for info in members
                          if PurePosixPath(name := info.filename).parent == parent
                          and PurePosixPath(name).stem.lower() == stem
                          and PurePosixPath(name).suffix.lower() in {".shp", ".shx", ".dbf", ".prj", ".cpg"}}
            missing = {".shp", ".shx", ".dbf"} - set(components)
            if missing:
                raise ValueError(f"GSHHG Level-1 archive component(s) missing: {', '.join(sorted(missing))}")
            output_dir = dest / "GSHHS_shp" / "h"
            output_dir.mkdir(parents=True, exist_ok=True)
            targets = [output_dir / f"GSHHS_h_L1{suffix}" for suffix in components]
            existing = [path for path in targets if path.exists()]
            if existing:
                raise FileExistsError(f"Refusing to overwrite existing GSHHG files: {', '.join(map(str, existing))}")
            for suffix, info in components.items():
                target = output_dir / f"GSHHS_h_L1{suffix}"
                with archive.open(info) as source, target.open("wb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Corrupt GSHHG ZIP archive: {archive_path}") from exc
    return dest / "GSHHS_shp" / "h" / "GSHHS_h_L1.shp"


@dataclass
class CoastlineContext:
    raster_crs: CRS
    transform: rasterio.Affine
    width: int
    height: int
    bounds: tuple[float, float, float, float]
    land: Any
    coastline: Any
    shoreline_zone: Any
    warnings: list[str]
    skipped_features: int
    loaded_features: int
    shoreline_buffer_m: float
    shoreline_source: str
    raster_source: str


def _validate_buffer(buffer_m: float) -> float:
    if isinstance(buffer_m, bool) or not math.isfinite(float(buffer_m)) or float(buffer_m) < 0:
        raise ValueError("Shoreline buffer must be a finite, non-negative distance in metres")
    return float(buffer_m)


def _raster_crs_and_extent(raster_path: str | Path) -> tuple[CRS, Any, int, int, tuple[float, float, float, float], Any]:
    with rasterio.open(raster_path) as ds:
        if ds.crs is None:
            raise ValueError("Input raster has no georeferenced CRS")
        crs = CRS.from_user_input(ds.crs)
        if not crs.is_projected or not crs.axis_info or any(
            abs(axis.unit_conversion_factor - 1.0) > 1e-8 for axis in crs.axis_info[:2]
        ):
            raise ValueError("Raster CRS must be projected with metre units to measure the shoreline buffer")
        determinant = ds.transform.a * ds.transform.e - ds.transform.b * ds.transform.d
        if determinant == 0 or not all(math.isfinite(v) for v in ds.transform[:6]):
            raise ValueError("Input raster has an invalid affine transform")
        return crs, ds.transform, ds.width, ds.height, ds.bounds, ds.profile.copy()


def load_coastline_context(raster_path: str | Path, shoreline_shp: str | Path,
                           shoreline_buffer_m: float = 1000.0) -> CoastlineContext:
    buffer_m = _validate_buffer(shoreline_buffer_m)
    raster_crs, affine, width, height, raster_bounds, _ = _raster_crs_and_extent(raster_path)
    shp = Path(shoreline_shp)
    for suffix in (".shp", ".shx", ".dbf"):
        if not shp.with_suffix(suffix).is_file():
            raise FileNotFoundError(f"Required shoreline shapefile component is missing: {shp.with_suffix(suffix)}")
    try:
        reader = shapefile.Reader(str(shp))
        source_count = len(reader)
    except Exception as exc:
        raise ValueError(f"Unable to read coastline shapefile {shp}: {exc}") from exc
    if source_count == 0:
        reader.close()
        raise ValueError(f"Coastline shapefile contains no features: {shp}")
    west, south, east, north = transform_bounds(raster_crs, "EPSG:4326", *raster_bounds, densify_pts=41)
    lat_pad = buffer_m / 110_000.0 + 1e-6
    cos_lat = max(0.01, math.cos(math.radians(max(abs(south), abs(north)))))
    lon_pad = buffer_m / (110_000.0 * cos_lat) + 1e-6
    # Clip at ROI + buffer bounds; projection is local (the raster CRS) and input DBF/geometry data are never changed.
    clip_bounds = box(raster_bounds[0] - buffer_m, raster_bounds[1] - buffer_m,
                      raster_bounds[2] + buffer_m, raster_bounds[3] + buffer_m)
    to_raster = Transformer.from_crs("EPSG:4326", raster_crs, always_xy=True).transform
    land_parts = []
    warnings: list[str] = []
    skipped = 0
    loaded = 0
    try:
        for index, record in enumerate(reader.iterShapeRecords()):
            shp_geometry = record.shape
            if not shp_geometry.points:
                continue
            xmin, ymin, xmax, ymax = shp_geometry.bbox
            if xmax < west - lon_pad or xmin > east + lon_pad or ymax < south - lat_pad or ymin > north + lat_pad:
                continue
            try:
                geom = shapely_shape(shp_geometry.__geo_interface__)
                if geom.is_empty:
                    continue
                if not geom.is_valid:
                    geom = geom.buffer(0)
                    warnings.append(f"Feature {index} was invalid and repaired using buffer(0)")
                if geom.is_empty or not geom.is_valid:
                    skipped += 1
                    warnings.append(f"Feature {index} could not be repaired and was skipped")
                    continue
                projected = shapely_transform(
                    geom, lambda coords: np.column_stack(to_raster(coords[:, 0], coords[:, 1]))
                )
                clipped = projected.intersection(clip_bounds)
                if not clipped.is_empty:
                    land_parts.append(clipped)
                    loaded += 1
            except Exception as exc:
                skipped += 1
                warnings.append(f"Feature {index} was skipped: {exc}")
    finally:
        reader.close()
    if land_parts:
        land = unary_union(land_parts)
        # Remove artificial boundary segments introduced by clipping the land polygons.
        coastline = land.boundary.difference(clip_bounds.boundary)
        zone = land.buffer(buffer_m).difference(land).intersection(clip_bounds) if buffer_m > 0 else GeometryCollection()
    else:
        land = coastline = zone = GeometryCollection()
    return CoastlineContext(raster_crs, affine, width, height, raster_bounds, land, coastline, zone,
                            warnings, skipped, loaded, buffer_m, str(shp.resolve()), str(Path(raster_path).resolve()))


def _save_land_mask(raster_path: str | Path, context: CoastlineContext,
                    output_path: str | Path) -> dict[str, Any]:
    mask = np.zeros((context.height, context.width), dtype=np.uint8)
    if not context.land.is_empty:
        shapes = [(context.land, 1)]
        if not context.shoreline_zone.is_empty:
            shapes.append((context.shoreline_zone, 2))
        mask = rasterize(shapes,
                         out_shape=mask.shape, transform=context.transform, fill=0, dtype="uint8")
    with rasterio.open(raster_path) as src:
        valid = src.read_masks(1) != 0
        mask[~valid] = 255
        profile = src.profile.copy()
    profile.update(driver="GTiff", count=1, dtype="uint8", compress="deflate", predictor=2,
                   nodata=255, BIGTIFF="IF_SAFER")
    # Small synthetic and preview rasters cannot use tiled blocks smaller than 16px.
    # Larger products use standard 256px blocks for efficient windowed access.
    profile.pop("blockxsize", None)
    profile.pop("blockysize", None)
    profile.update(tiled=context.width >= 256 and context.height >= 256)
    if profile["tiled"]:
        profile.update(blockxsize=256, blockysize=256)
    output = Path(output_path)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing mask: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(output, "w", **profile) as dst:
        dst.write(mask, 1)
        dst.set_band_description(1, "Land and shoreline screening classes")
        dst.update_tags(1, class_0="OPEN_WATER", class_1="LAND", class_2="SHORELINE_ZONE", class_255="NODATA")
        dst.update_tags(dataset="GSHHG", dataset_version=GSHHG_VERSION, hierarchy="high-resolution Level 1 land polygons",
                        shoreline_buffer_m=str(context.shoreline_buffer_m), units="metres",
                        shoreline_source=context.shoreline_source, raster_source=context.raster_source,
                        attribution=GSHHG_ATTRIBUTION, license=GSHHG_LICENSE,
                        classification="Land takes precedence; shoreline zone is the outside buffer from land boundary.")
    return {"mask_path": str(output), "width": context.width, "height": context.height,
            "crs": context.raster_crs.to_string(), "class_values": MASK_CLASSES,
            "loaded_features": context.loaded_features, "skipped_features": context.skipped_features,
            "warnings": context.warnings}


def generate_land_mask(raster_path: str | Path, shoreline_shp: str | Path, output_path: str | Path,
                       shoreline_buffer_m: float = 1000.0) -> dict[str, Any]:
    _validate_new_outputs((output_path,), (raster_path, shoreline_shp))
    context = load_coastline_context(raster_path, shoreline_shp, shoreline_buffer_m)
    return _save_land_mask(raster_path, context, output_path)


def _validate_existing_mask(path: str | Path, context: CoastlineContext) -> dict[str, Any]:
    with rasterio.open(path) as mask:
        tags = mask.tags()
        if (mask.width, mask.height) != (context.width, context.height) or mask.transform != context.transform:
            raise ValueError(f"Existing mask is not aligned to the input raster: {path}")
        if mask.crs is None or CRS.from_user_input(mask.crs) != context.raster_crs:
            raise ValueError(f"Existing mask CRS does not match the input raster: {path}")
        expected = {
            "dataset": "GSHHG", "dataset_version": GSHHG_VERSION,
            "shoreline_buffer_m": str(context.shoreline_buffer_m),
            "shoreline_source": context.shoreline_source, "raster_source": context.raster_source,
        }
        if any(tags.get(key) != value for key, value in expected.items()):
            raise ValueError(f"Existing mask metadata does not match this screening request: {path}")
    return {"mask_path": str(Path(path)), "width": context.width, "height": context.height,
            "crs": context.raster_crs.to_string(), "class_values": MASK_CLASSES,
            "loaded_features": context.loaded_features, "skipped_features": context.skipped_features,
            "warnings": context.warnings, "reused": True}


def _validate_new_outputs(outputs: tuple[str | Path, ...], inputs: tuple[str | Path, ...]) -> None:
    resolved_outputs = [Path(path).resolve() for path in outputs]
    resolved_inputs = {Path(path).resolve() for path in inputs}
    if len(set(resolved_outputs)) != len(resolved_outputs):
        raise ValueError("Mask and report outputs must use different paths")
    if any(path in resolved_inputs for path in resolved_outputs):
        raise ValueError("Output paths must not overwrite source rasters, detection reports, or shoreline data")
    existing = [str(path) for path in resolved_outputs if path.exists()]
    if existing:
        raise FileExistsError(f"Refusing to overwrite existing output(s): {', '.join(existing)}")


def _candidate_geometry(detection: dict[str, Any], to_raster: Transformer) -> tuple[Any | None, str, list[str]]:
    warnings: list[str] = []
    footprint = detection.get("footprint_geojson") or detection.get("footprint")
    method = "footprint_geojson"
    if footprint is not None:
        try:
            assert footprint is not None
            if isinstance(footprint, str):
                footprint = json.loads(footprint)
            if not isinstance(footprint, dict):
                raise ValueError("footprint must be a GeoJSON geometry object")
            geom = shapely_shape(footprint)
            if geom.is_empty or not geom.is_valid:
                raise ValueError("footprint is empty or invalid")
            return shapely_transform(
                geom, lambda coords: np.column_stack(to_raster.transform(coords[:, 0], coords[:, 1]))
            ), method, warnings
        except Exception as exc:
            warnings.append(f"footprint could not be used: {exc}")
    try:
        lon = detection.get("longitude")
        lat = detection.get("latitude")
        if lon is None or lat is None:
            geo = detection.get("geolocation") or {}
            lon, lat = geo.get("longitude", geo.get("center_lon")), geo.get("latitude", geo.get("center_lat"))
        if lon is None or lat is None:
            raise ValueError("center longitude or latitude is missing")
        lon, lat = float(str(lon)), float(str(lat))
        if not math.isfinite(lon) or not math.isfinite(lat) or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("center is not a valid WGS84 coordinate")
        from shapely.geometry import Point
        geom = Point(lon, lat)
        return shapely_transform(
            geom, lambda coords: np.column_stack(to_raster.transform(coords[:, 0], coords[:, 1]))
        ), "geographic_center", warnings
    except Exception as exc:
        warnings.append(f"geographic center could not be used: {exc}")
        return None, "unavailable", warnings


def screen_detections(raster_path: str | Path, detections_path: str | Path, shoreline_shp: str | Path,
                      output_path: str | Path, mask_output_path: str | Path,
                      shoreline_buffer_m: float = 1000.0) -> dict[str, Any]:
    _validate_new_outputs((output_path,), (raster_path, detections_path, shoreline_shp, mask_output_path))
    context = load_coastline_context(raster_path, shoreline_shp, shoreline_buffer_m)
    mask_result = (_validate_existing_mask(mask_output_path, context) if Path(mask_output_path).exists()
                   else _save_land_mask(raster_path, context, mask_output_path))
    source = json.loads(Path(detections_path).read_text(encoding="utf-8"))
    if not isinstance(source, dict) or not isinstance(source.get("detections", []), list):
        raise ValueError("Detection report must be a JSON object containing a detections list")
    to_raster = Transformer.from_crs("EPSG:4326", context.raster_crs, always_xy=True)
    raster_extent = box(*context.bounds)
    annotated = []
    counts = {label: 0 for label in ("LAND", "SHORELINE_ZONE", "OPEN_WATER", "UNCLASSIFIED", "OUTSIDE_RASTER")}
    warnings = list(context.warnings)
    for detection in source.get("detections", []):
        if not isinstance(detection, dict):
            detection = {"original_value": detection}
        geom, method, geometry_warnings = _candidate_geometry(detection, to_raster)
        classification: str
        distance = None
        intersects_land = None
        if geom is None:
            classification = "UNCLASSIFIED"
        else:
            geometry = cast(BaseGeometry, geom)
            if not geometry.intersects(raster_extent):
                classification = "OUTSIDE_RASTER"
                intersects_land = None
                distance = None
                geometry_warnings.append("outside raster; land intersection and coastline distance were not evaluated")
            else:
                clipped = geometry.intersection(raster_extent)
                intersects_land = bool(clipped.intersects(context.land)) if not context.land.is_empty else False
                distance = float(clipped.distance(context.coastline)) if not context.coastline.is_empty else None
                if intersects_land:
                    classification = "LAND"
                elif context.shoreline_buffer_m > 0 and not clipped.distance(context.land) > context.shoreline_buffer_m:
                    classification = "SHORELINE_ZONE"
                else:
                    classification = "OPEN_WATER"
        warnings.extend(f"{detection.get('detection_id', 'unknown')}: {warning}" for warning in geometry_warnings)
        counts[classification] += 1
        item = dict(detection)
        item["coastal_screening"] = {
            "original_detection_id": detection.get("detection_id"),
            "classification": classification,
            "distance_to_coastline_m": distance,
            "footprint_intersects_land": intersects_land,
            "classification_method": method,
            "shoreline_dataset": "GSHHG",
            "shoreline_dataset_version": GSHHG_VERSION,
            "shoreline_buffer_m": context.shoreline_buffer_m,
            "geometry_warnings": geometry_warnings,
        }
        annotated.append(item)
    result = {**source, "detections": annotated,
              "coastal_screening": {
                  "summary": {"total_detections": len(annotated), **counts},
                  "dataset": {"name": "GSHHG", "version": GSHHG_VERSION, "source": GSHHG_SOURCE,
                              "hierarchy": "high-resolution Level 1 land polygons", "attribution": GSHHG_ATTRIBUTION,
                              "license": GSHHG_LICENSE},
                  "parameters": {"shoreline_buffer_m": context.shoreline_buffer_m,
                                 "raster": str(Path(raster_path)), "mask_output": str(Path(mask_output_path)),
                                 "mask_class_values": MASK_CLASSES},
                  "mask_generation": mask_result,
                  "skipped_feature_count": context.skipped_features,
                  "warnings": warnings,
                  "interpretation": "Screening annotation only; OPEN_WATER is not vessel identification."}}
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
