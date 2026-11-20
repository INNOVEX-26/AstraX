from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.transform import from_origin

from person1_app.roi import (
    ROI_SIZE_M,
    SceneInfo,
    inspect_sentinel_scene,
    plan_roi,
    write_scene_footprint_report,
)
from person1_app.snap import build_grd_preprocessing_graph
from person1_app.geo import local_utm_crs


SYNTHETIC_CRS = "EPSG:32644"
TRANSFORMER_TO_GEO = Transformer.from_crs(SYNTHETIC_CRS, "EPSG:4326", always_xy=True)
TRANSFORMER_TO_UTM = Transformer.from_crs("EPSG:4326", SYNTHETIC_CRS, always_xy=True)


def _scene(extent: float = 100_000) -> SceneInfo:
    cx, cy = 500_000, 1_500_000
    ring_projected = [(cx - extent, cy - extent), (cx + extent, cy - extent),
                      (cx + extent, cy + extent), (cx - extent, cy + extent)]
    ring = tuple(TRANSFORMER_TO_GEO.transform(x, y) for x, y in ring_projected)
    return SceneInfo("synthetic.zip", "synthetic", "S1D", ring, ring, 9, ("VH", "VV"),
                     ({"polarization": "VV"}, {"polarization": "VH"}),
                     {"VV": (100, 100), "VH": (100, 100)})


def _to_geojson(ring):
    coords = [list(point) for point in ring]
    coords.append(coords[0])
    return {"type": "Polygon", "coordinates": [coords]}


def _synthetic_safe_directory(tmp_path):
    safe = tmp_path / "S1A_IW_GRDH_1SDV_20261119T041234_TEST.SAFE"
    (safe / "annotation").mkdir(parents=True)
    (safe / "manifest.safe").write_text(
        "<xfdu><coordinates>60.0,4.0 60.0,4.2 60.2,4.2 60.2,4.0</coordinates></xfdu>",
        encoding="utf-8",
    )
    points = "".join(
        f"<geolocationGridPoint><latitude>{lat}</latitude><longitude>{lon}</longitude></geolocationGridPoint>"
        for lon, lat in ((4.0, 60.0), (4.2, 60.0), (4.2, 60.2), (4.0, 60.2))
    )
    for polarization in ("vv", "vh"):
        (safe / "annotation" / f"s1a-iw-grd-{polarization}-synthetic.xml").write_text(
            "<product><imageInformation><numberOfLines>100</numberOfLines>"
            f"<numberOfSamples>100</numberOfSamples></imageInformation><geolocationGridPointList>{points}</geolocationGridPointList></product>",
            encoding="utf-8",
        )
    return safe


def test_center_generates_metric_50km_square_and_geo_transform():
    scene = _scene()
    lon, lat = TRANSFORMER_TO_GEO.transform(500_000, 1_500_000)
    plan = plan_roi(scene, center=(lon, lat))
    assert plan.projected_crs == SYNTHETIC_CRS
    assert plan.width_m == pytest.approx(ROI_SIZE_M)
    assert plan.height_m == pytest.approx(ROI_SIZE_M)
    assert plan.area_m2 == pytest.approx(2_500_000_000)
    assert plan.intersection_fraction == pytest.approx(1)
    x, y = TRANSFORMER_TO_UTM.transform(*plan.ring_wgs84[0])
    assert x == pytest.approx(475_000, abs=1e-4)
    assert y == pytest.approx(1_475_000, abs=1e-4)


def test_geojson_square_input_has_exact_metric_dimensions():
    scene = _scene()
    lon, lat = TRANSFORMER_TO_GEO.transform(500_000, 1_500_000)
    centered = plan_roi(scene, center=(lon, lat))
    plan = plan_roi(scene, geojson=_to_geojson(centered.ring_wgs84))
    assert plan.width_m == pytest.approx(ROI_SIZE_M)
    assert plan.height_m == pytest.approx(ROI_SIZE_M)
    assert plan.area_m2 == pytest.approx(ROI_SIZE_M**2)


@pytest.mark.parametrize("center", [(181, 12), (80, 91), (float("nan"), 13), (80,), ("x", 13)])
def test_rejects_invalid_center_coordinates(center):
    with pytest.raises((ValueError, TypeError)):
        plan_roi(_scene(), center=center)


def test_rejects_roi_outside_scene_and_reports_intersection():
    scene = _scene(extent=30_000)
    lon, lat = TRANSFORMER_TO_GEO.transform(535_000, 1_500_000)
    with pytest.raises(ValueError, match=r"intersection is .* of 2500.000 km"):
        plan_roi(scene, center=(lon, lat))


@pytest.mark.parametrize("geometry", [
    {"type": "Point", "coordinates": [0, 0]},
    {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [0, 1], [1, 0], [0, 0]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1]]]},
    {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]], [[.1, .1], [.2, .1], [.2, .2], [.1, .1]]]},
    {"type": "Polygon", "coordinates": [[[181, 0], [182, 0], [182, 1], [181, 1], [181, 0]]]},
])
def test_rejects_invalid_or_wrong_sized_geojson(geometry):
    with pytest.raises(ValueError):
        plan_roi(_scene(), geojson=geometry)


def test_rejects_geojson_with_non_wgs84_crs():
    scene = _scene()
    lon, lat = TRANSFORMER_TO_GEO.transform(500_000, 1_500_000)
    ring = plan_roi(scene, center=(lon, lat)).ring_wgs84
    geometry = _to_geojson(ring)
    geometry["crs"] = {"type": "name", "properties": {"name": "EPSG:3857"}}
    with pytest.raises(ValueError, match="WGS84"):
        plan_roi(scene, geojson=geometry)


def test_scene_report_has_footprint_and_fit_area_artifacts(tmp_path):
    scene = _scene()
    files = write_scene_footprint_report(scene, tmp_path)
    assert set(files) == {"scene_metadata.json", "scene_footprint.geojson", "scene_footprint.svg", "scene_footprint_report.md"}
    assert "50 km" in (tmp_path / "scene_footprint_report.md").read_text(encoding="utf-8")
    collection = json.loads((tmp_path / "scene_footprint.geojson").read_text(encoding="utf-8"))
    assert len(collection["features"]) == 2
    assert "polygon" in (tmp_path / "scene_footprint.svg").read_text(encoding="utf-8")


def test_auto_local_utm_handles_zone_special_cases_and_southern_hemisphere():
    assert local_utm_crs(4.0, 60.0).to_epsg() == 32632  # Norway exception
    assert local_utm_crs(15.0, 78.0).to_epsg() == 32633  # Svalbard exception
    assert local_utm_crs(18.0, -34.0).to_epsg() == 32734
    with pytest.raises(ValueError, match="outside 80°S–84°N"):
        local_utm_crs(0, 85)


def test_safe_directory_geolocation_selects_local_crs_for_snap_graph_and_report(tmp_path):
    source = _synthetic_safe_directory(tmp_path)
    scene = inspect_sentinel_scene(source)
    assert scene.mission == "S1A"
    assert scene.polarizations == ("VH", "VV")

    graph = build_grd_preprocessing_graph(source, tmp_path / "out.tif")
    terrain = next(node for node in graph.getroot().findall("node") if node.get("id") == "Terrain-Correction")
    assert terrain.findtext("parameters/mapProjection") == "EPSG:32632"

    report_dir = tmp_path / "report"
    write_scene_footprint_report(scene, report_dir)
    metadata = json.loads((report_dir / "scene_metadata.json").read_text(encoding="utf-8"))
    assert metadata["fit_area_crs"] == "EPSG:32632"


def test_actual_zip_has_footprint_and_both_measurements():
    project_root = Path(__file__).resolve().parents[2]
    source = project_root / "data/satellite/raw/sentinel_scene/S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573.zip"
    if not source.is_file():
        pytest.skip("Downloaded scene is not available in this checkout")
    scene = inspect_sentinel_scene(source)
    west, south, east, north = scene.bounds
    assert (west, south, east, north) == pytest.approx((78.28, 12.15, 80.92, 14.364), abs=0.01)
    assert scene.polarizations == ("VH", "VV")
    assert scene.geolocation_point_count == 231
    manifest_lons, manifest_lats = zip(*scene.manifest_footprint_wgs84)
    assert (min(manifest_lons), min(manifest_lats), max(manifest_lons), max(manifest_lats)) == pytest.approx((78.287, 12.156, 80.920, 14.363), abs=0.001)
    assert scene.image_dimensions["VV"] == scene.image_dimensions["VH"] == (25145, 19660)
    assert all(m["measurement_member"] for m in scene.measurements)
    assert all(m["measurement_dtype"] == "uint16" for m in scene.measurements)
    assert all(m["measurement_internal_crs"] is None for m in scene.measurements)


def test_snap_roi_graph_places_subsets_around_science_steps_and_preserves_pols(tmp_path):
    graph = build_grd_preprocessing_graph("source.zip", tmp_path / "out.tif", ("VV", "VH"), 10,
                                           SYNTHETIC_CRS, roi_wkt="POLYGON((0 0,1 0,1 1,0 1,0 0))",
                                           roi_early_wkt="POLYGON((-1 -1,2 -1,2 2,-1 2,-1 -1))")
    nodes = graph.getroot().findall("node")
    ids = [node.get("id") for node in nodes]
    assert ids == ["Read", "Apply-Orbit-File", "Subset-PreProcessing", "ThermalNoiseRemoval",
                   "Remove-GRD-Border-Noise", "Calibration", "Terrain-Correction", "Subset-Final-ROI", "Write"]
    assert nodes[2].findtext("operator") == "Subset"
    assert nodes[2].findtext("parameters/copyMetadata") == "true"
    assert nodes[2].findtext("parameters/geoRegion").startswith("POLYGON")
    assert nodes[3].find("sources/sourceProduct").get("refid") == "Subset-PreProcessing"
    assert nodes[5].findtext("parameters/selectedPolarisations") == "VV,VH"
    assert nodes[5].findtext("parameters/outputSigmaBand") == "true"
    assert nodes[5].findtext("parameters/outputImageScaleInDb") == "false"
    assert nodes[6].findtext("parameters/pixelSpacingInMeter") == "10.0"
    assert nodes[6].findtext("parameters/mapProjection") == SYNTHETIC_CRS
    assert nodes[6].findtext("parameters/nodataValueAtSea") == "false"
    assert nodes[7].find("sources/sourceProduct").get("refid") == "Terrain-Correction"
    assert nodes[8].find("sources/sourceProduct").get("refid") == "Subset-Final-ROI"


def test_snap_roi_cli_accepts_both_selection_methods():
    from person1_app.cli import build_parser

    center = build_parser().parse_args(["roi-process", "--input", "scene.zip", "--center", "80.1", "13.2"])
    polygon = build_parser().parse_args(["roi-process", "--input", "scene.zip", "--geojson", "roi.geojson"])
    configured = build_parser().parse_args(["roi-process", "--input", "scene.zip", "--roi-config", "roi.json"])
    assert center.center == [80.1, 13.2]
    assert str(polygon.geojson) == "roi.geojson"
    assert str(configured.roi_config) == "roi.json"


def test_full_scene_graph_is_unchanged_without_roi(tmp_path):
    graph = build_grd_preprocessing_graph("source.zip", tmp_path / "out.tif", target_crs=SYNTHETIC_CRS)
    ids = [node.get("id") for node in graph.getroot().findall("node")]
    assert ids == ["Read", "Apply-Orbit-File", "ThermalNoiseRemoval", "Remove-GRD-Border-Noise",
                   "Calibration", "Terrain-Correction", "Write"]


def test_synthetic_raster_inspection_preserves_crs_affine_nodata_and_two_bands(tmp_path):
    raster = tmp_path / "synthetic_roi.tif"
    expected_transform = from_origin(500_000, 1_500_000, 10, 10)
    expected_nodata = -9999.0
    data = np.ones((2, 64, 64), dtype=np.float32)
    data[:, 0, 0] = expected_nodata
    with rasterio.open(raster, "w", driver="GTiff", width=64, height=64, count=2,
                       dtype="float32", crs=SYNTHETIC_CRS, transform=expected_transform,
                       nodata=expected_nodata) as dst:
        dst.write(data)
        dst.set_band_description(1, "Sigma0_VV")
        dst.set_band_description(2, "Sigma0_VH")
    with rasterio.open(raster) as src:
        assert src.count == 2
        assert src.crs.to_string() == SYNTHETIC_CRS
        assert src.transform == expected_transform
        assert src.nodatavals == (expected_nodata, expected_nodata)
        assert src.descriptions == ("Sigma0_VV", "Sigma0_VH")
        assert np.ma.getmaskarray(src.read(1, masked=True))[0, 0]
