from __future__ import annotations

import json
import zipfile

import numpy as np
import pytest
import rasterio
import shapefile
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import Point, mapping

from person1_app.coastline import (
    extract_gshhg_level1,
    generate_land_mask,
    load_coastline_context,
    screen_detections,
)
from person1_app.review import create_review_overlay


CRS = "EPSG:32644"
TO_GEO = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
TO_UTM = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
TRANSFORM = from_origin(500_000, 1_500_000, 100, 100)


def make_raster(path, crs=CRS):
    with rasterio.open(path, "w", driver="GTiff", width=30, height=30, count=2,
                       dtype="float32", crs=crs, transform=TRANSFORM, nodata=-9999) as dst:
        values = np.ones((30, 30), dtype="float32")
        values[0, 0] = -9999
        dst.write(values, 1)
        dst.write(np.ones((30, 30), dtype="float32") * 2, 2)
    return path


def geo_ring(coords):
    ring = [TO_GEO.transform(x, y) for x, y in coords]
    ring = ring if ring[0] == ring[-1] else [*ring, ring[0]]
    signed_area = sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
                      for i in range(len(ring) - 1))
    return ring[::-1] if signed_area > 0 else ring


def make_shapefile(path, polygons):
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = shapefile.Writer(str(path), shapeType=shapefile.POLYGON)
    writer.field("id", "N")
    for index, polygon in enumerate(polygons):
        writer.poly([geo_ring(polygon)])
        writer.record(index)
    writer.close()
    path.with_suffix(".prj").write_text("GEOGCS[\"WGS 84\"]", encoding="utf-8")
    return path


def land_shapefile(path):
    return make_shapefile(path, [[(500_000, 1_497_000), (501_000, 1_497_000),
                                  (501_000, 1_500_000), (500_000, 1_500_000)]])


def point_geo(x, y):
    lon, lat = TO_GEO.transform(x, y)
    return mapping(Point(lon, lat))


def test_loads_coastline_transforms_wgs84_to_raster_crs_and_filters_outside(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    shp = make_shapefile(tmp_path / "coast.shp", [
        [(500_000, 1_497_000), (501_000, 1_497_000), (501_000, 1_500_000), (500_000, 1_500_000)],
        [(600_000, 1_497_000), (601_000, 1_497_000), (601_000, 1_500_000), (600_000, 1_500_000)],
    ])
    context = load_coastline_context(raster, shp, 1000)
    assert context.loaded_features == 1
    assert context.land.bounds[0] == pytest.approx(500_000, abs=0.1)
    assert context.land.bounds[2] == pytest.approx(501_000, abs=0.1)


def test_missing_corrupt_and_empty_shapefiles_are_actionable(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    with pytest.raises(FileNotFoundError, match="component"):
        load_coastline_context(raster, tmp_path / "missing.shp")
    corrupt = tmp_path / "bad.shp"
    for ext in (".shp", ".shx", ".dbf"):
        corrupt.with_suffix(ext).write_bytes(b"bad")
    with pytest.raises(ValueError, match="Unable to read"):
        load_coastline_context(raster, corrupt)
    empty = make_shapefile(tmp_path / "empty.shp", [])
    with pytest.raises(ValueError, match="no features"):
        load_coastline_context(raster, empty)


def test_invalid_polygon_is_repaired_and_recorded(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    bowtie = [(500_100, 1_497_100), (500_900, 1_499_900), (500_100, 1_499_900), (500_900, 1_497_100)]
    context = load_coastline_context(raster, make_shapefile(tmp_path / "invalid.shp", [bowtie]), 100)
    assert context.warnings
    assert "repaired" in context.warnings[0]
    assert context.loaded_features == 1


def test_mask_values_alignment_nodata_and_buffer(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    shp = land_shapefile(tmp_path / "land.shp")
    mask_path = tmp_path / "mask.tif"
    generate_land_mask(raster, shp, mask_path, 1000)
    with rasterio.open(raster) as source, rasterio.open(mask_path) as mask:
        data = mask.read(1)
        assert (mask.width, mask.height, mask.transform, mask.crs) == (source.width, source.height, source.transform, source.crs)
        assert data[15, 2] == 1  # land
        assert data[15, 15] == 2  # buffered sea side
        assert data[15, 25] == 0  # open water
        assert data[0, 0] == 255
        assert mask.nodata == 255


def test_mask_invalid_crs_and_buffer_are_rejected(tmp_path):
    geographic = make_raster(tmp_path / "geographic.tif", "EPSG:4326")
    shp = land_shapefile(tmp_path / "land.shp")
    with pytest.raises(ValueError, match="projected"):
        generate_land_mask(geographic, shp, tmp_path / "bad.tif")
    raster = make_raster(tmp_path / "roi.tif")
    for value in (-1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="non-negative"):
            generate_land_mask(raster, shp, tmp_path / "bad.tif", value)


def test_zero_buffer_does_not_mark_land_boundary_as_a_zone(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    generate_land_mask(raster, land_shapefile(tmp_path / "land.shp"), tmp_path / "zero.tif", 0)
    with rasterio.open(tmp_path / "zero.tif") as mask:
        data = mask.read(1)
        assert data[15, 9] == 1
        assert data[15, 10] == 0
        assert 2 not in data


def test_screening_classifies_preserves_original_and_counts(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    shp = land_shapefile(tmp_path / "land.shp")
    original = {"detection_id": "land-1", "custom": "keep", "footprint_geojson": point_geo(500_500, 1_498_000)}
    detections = [
        original,
        {"detection_id": "shore-1", "footprint_geojson": point_geo(501_500, 1_498_000)},
        {"detection_id": "water-1", "footprint_geojson": point_geo(502_500, 1_498_000)},
        {"detection_id": "center-1", "latitude": TO_GEO.transform(502_500, 1_498_000)[1],
         "longitude": TO_GEO.transform(502_500, 1_498_000)[0]},
        {"detection_id": "outside-1", "footprint_geojson": point_geo(510_000, 1_498_000)},
        {"detection_id": "missing-1"},
    ]
    report_path = tmp_path / "input.json"
    report_path.write_text(json.dumps({"band": 1, "detections": detections, "note": "unchanged"}), encoding="utf-8")
    output = tmp_path / "screened.json"
    result = screen_detections(raster, report_path, shp, output, tmp_path / "mask.tif", 1000)
    classes = [item["coastal_screening"]["classification"] for item in result["detections"]]
    assert classes == ["LAND", "SHORELINE_ZONE", "OPEN_WATER", "OPEN_WATER", "OUTSIDE_RASTER", "UNCLASSIFIED"]
    assert result["detections"][0]["custom"] == "keep"
    assert original not in detections[1:]
    assert result["note"] == "unchanged"
    assert result["detections"][3]["coastal_screening"]["classification_method"] == "geographic_center"
    assert result["coastal_screening"]["summary"] == {
        "total_detections": 6, "LAND": 1, "SHORELINE_ZONE": 1, "OPEN_WATER": 2,
        "UNCLASSIFIED": 1, "OUTSIDE_RASTER": 1,
    }
    assert json.loads(output.read_text(encoding="utf-8"))["detections"] == result["detections"]
    original_output = output.read_bytes()
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        screen_detections(raster, report_path, shp, output, tmp_path / "mask.tif", 1000)
    assert output.read_bytes() == original_output


def test_empty_roi_land_layer_produces_open_water_mask(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    shp = make_shapefile(tmp_path / "elsewhere.shp", [[(600_000, 1_497_000), (601_000, 1_497_000),
                                                         (601_000, 1_499_000), (600_000, 1_499_000)]])
    generate_land_mask(raster, shp, tmp_path / "mask.tif", 100)
    with rasterio.open(tmp_path / "mask.tif") as mask:
        data = mask.read(1)
        assert data[0, 0] == 255
        assert np.all(data[1:, :] == 0)
        assert np.all(data[0, 1:] == 0)


def test_vv_and_vh_reports_are_screened_independently_and_invalid_footprint_falls_back(tmp_path):
    raster = make_raster(tmp_path / "roi.tif")
    shp = land_shapefile(tmp_path / "land.shp")
    lon, lat = TO_GEO.transform(502_500, 1_498_000)
    candidate = {
        "detection_id": "candidate-1",
        "footprint_geojson": {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]},
        "longitude": lon,
        "latitude": lat,
        "preserved": {"source": "experiment"},
    }
    for band, polarization in ((1, "VV"), (2, "VH")):
        source = tmp_path / f"{polarization}.json"
        source.write_text(json.dumps({"band": band, "detections": [candidate]}), encoding="utf-8")
        screened = screen_detections(raster, source, shp, tmp_path / f"{polarization}_screened.json",
                                     tmp_path / "shared_mask.tif", 1000)
        record = screened["detections"][0]
        assert screened["band"] == band
        assert record["preserved"] == candidate["preserved"]
        assert record["coastal_screening"]["classification"] == "OPEN_WATER"
        assert record["coastal_screening"]["classification_method"] == "geographic_center"
        assert any("footprint could not be used" in warning
                   for warning in record["coastal_screening"]["geometry_warnings"])
        assert screened["coastal_screening"]["mask_generation"].get("reused", False) == (band == 2)


def test_level1_archive_extracts_only_selected_components_and_rejects_traversal(tmp_path):
    archive = tmp_path / "data.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for suffix, content in ((".shp", b"shape"), (".shx", b"index"), (".dbf", b"table"), (".prj", b"crs")):
            zf.writestr(f"GSHHS_shp/h/GSHHS_h_L1{suffix}", content)
        zf.writestr("GSHHS_shp/i/GSHHS_i_L1.shp", b"other resolution")
        zf.writestr("GSHHS_shp/h/GSHHS_h_L2.shp", b"other hierarchy")
    extracted = extract_gshhg_level1(archive, tmp_path / "out")
    assert extracted.exists()
    assert len(list((tmp_path / "out").rglob("*"))) == 6
    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as zf:
        zf.writestr("../escape.shp", b"bad")
    with pytest.raises(ValueError, match="Unsafe path"):
        extract_gshhg_level1(unsafe, tmp_path / "unsafe_out")


def test_overlay_band_inference_override_and_validation(tmp_path):
    raster = tmp_path / "two.tif"
    data1 = np.tile(np.arange(32, dtype=np.float32), (32, 1))
    data2 = np.full((32, 32), 7, dtype=np.float32)
    with rasterio.open(raster, "w", driver="GTiff", width=32, height=32, count=2, dtype="float32",
                       crs=CRS, transform=from_origin(500_000, 1_500_000, 10, 10)) as ds:
        ds.write(data1, 1)
        ds.write(data2, 2)
    report = tmp_path / "band2.json"
    report.write_text(json.dumps({"band": 2, "detections": [{"detection_id": "VH-1", "bbox_px": [15, 15, 17, 17]}]}))
    result = create_review_overlay(raster, report, tmp_path / "overlay.png", tmp_path / "crops")
    assert result["band"] == 2
    with rasterio.open(raster) as ds:
        assert ds.read(2)[0, 0] == 7
    # Constant Band 2 renders as black; Band 1 would retain a visible gradient.
    from PIL import Image
    crop = np.asarray(Image.open(tmp_path / "crops" / "VH-1.png"))
    assert np.all(crop[0, 0] == 0)
    override = create_review_overlay(raster, report, tmp_path / "overlay1.png", tmp_path / "crops1", band=1)
    assert override["band"] == 1
    with pytest.raises(ValueError, match="does not exist"):
        create_review_overlay(raster, report, tmp_path / "bad.png", band=3)
    with pytest.raises(ValueError, match="positive integer"):
        create_review_overlay(raster, report, tmp_path / "bad.png", band=0)

