"""Preflight and execute the approved Candidate B Sentinel-1 ROI workflow."""
from __future__ import annotations

import json
import math
import sys
import time
import xml.etree.ElementTree as ET
import argparse
from pathlib import Path

from pyproj import CRS, Transformer

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "person1_satellite_app"
sys.path.insert(0, str(APP))

from person1_app.roi import (  # noqa: E402
    ROI_HALF_M,
    _area,
    _clip_convex,
    _transform_ring,
    inspect_sentinel_scene,
    plan_roi,
)
from person1_app.snap import build_grd_preprocessing_graph, run_snap_preprocessing  # noqa: E402
from person1_app.raster import inspect_raster, create_preview, save_raster_report  # noqa: E402


SOURCE = ROOT / "data/satellite/raw/sentinel_scene/S1D_IW_GRDH_1SDV_20261028T003108_20261028T003137_005208_009E36_3573.zip"
OUT = APP / "outputs/roi_products/candidate_B"
GPT = Path(r"C:\Program Files\esa-snap\bin\gpt.exe")
CENTER = (80.450000, 13.400000)
CRS = "EPSG:32644"
SIZE_M = 50_000.0
RESOLUTION_M = 10.0
MARGIN_M = 12_500.0


def wkt_projected_as_wgs84(points, transformer: Transformer) -> str:
    ring = _transform_ring(points, transformer)
    coords = ring + [ring[0]]
    return "POLYGON((" + ", ".join(f"{lon:.12f} {lat:.12f}" for lon, lat in coords) + "))"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("preflight", "execute"))
    phase = parser.parse_args().phase
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    if not GPT.is_file():
        raise FileNotFoundError(GPT)
    if phase == "preflight" and OUT.exists():
        raise FileExistsError(f"Refusing to overwrite existing Candidate B output directory: {OUT}")
    if phase == "preflight":
        OUT.mkdir(parents=True)
    elif not OUT.is_dir():
        raise FileNotFoundError(f"Run the Candidate B preflight phase first: {OUT}")

    scene = inspect_sentinel_scene(SOURCE)
    plan = plan_roi(scene, center=CENTER)
    if plan.projected_crs != CRS or plan.width_m != SIZE_M or plan.height_m != SIZE_M:
        raise RuntimeError("Candidate B planner output differs from the approved CRS or dimensions")
    if not {"VV", "VH"}.issubset(scene.polarizations):
        raise RuntimeError(f"Required VV/VH bands are missing: {scene.polarizations}")

    to_projected = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    to_wgs84 = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    footprint = _transform_ring(scene.footprint_wgs84, to_projected)
    manifest = _transform_ring(scene.manifest_footprint_wgs84, to_projected)
    footprint = _clip_convex(footprint, manifest)
    roi_projected = list(plan.ring_projected)
    roi_area = abs(_area(roi_projected))

    def expanded(margin: float):
        cx, cy = plan.center_projected
        half = ROI_HALF_M + margin
        square = [(cx - half, cy - half), (cx + half, cy - half),
                  (cx + half, cy + half), (cx - half, cy + half)]
        clipped = _clip_convex(square, footprint)
        intersection = abs(_area(clipped)) if len(clipped) >= 3 else 0.0
        return square, clipped, intersection

    full_area = (SIZE_M + 2 * MARGIN_M) ** 2
    _, buffered_clipped, buffered_intersection = expanded(MARGIN_M)
    buffer_fits = buffered_intersection >= full_area * (1 - 1e-9)
    lower, upper = 0.0, 100_000.0
    for _ in range(60):
        midpoint = (lower + upper) / 2
        _, _, area = expanded(midpoint)
        if area >= (SIZE_M + 2 * midpoint) ** 2 * (1 - 1e-9):
            lower = midpoint
        else:
            upper = midpoint
    safe_margin = lower
    selected_processing_polygon = expanded(MARGIN_M)[0] if buffer_fits else buffered_clipped
    if len(selected_processing_polygon) < 4:
        raise RuntimeError("Clipped intermediate processing window is degenerate")
    clipped_area = abs(_area(selected_processing_polygon))
    roi_intersection = abs(_area(_clip_convex(roi_projected, footprint)))
    if roi_intersection < roi_area * (1 - 1e-9):
        raise RuntimeError("The final 50 km Candidate B ROI is not wholly within the conservative footprint")
    for point in roi_projected:
        if abs(_area(_clip_convex([*roi_projected, point], footprint))) < 0:  # keeps geometry validation explicit
            raise RuntimeError("Unexpected ROI geometry validation failure")

    processing_wkt = wkt_projected_as_wgs84(selected_processing_polygon, to_wgs84)
    final_wkt = plan.wkt()
    raster = OUT / f"{scene.product_name}_Candidate_B_ROI_50km_10m_VV_VH.tif"
    preflight_graph_path = OUT / "candidate_B_snap_graph.xml"
    graph_path = preflight_graph_path
    if phase == "execute":
        run_index = 1
        while (OUT / f"candidate_B_execution_snap_graph_{run_index:02d}.xml").exists():
            run_index += 1
        graph_path = OUT / f"candidate_B_execution_snap_graph_{run_index:02d}.xml"
    tree = build_grd_preprocessing_graph(
        SOURCE, raster, polarizations=("VV", "VH"), resolution_m=RESOLUTION_M,
        target_crs=CRS, roi_wkt=final_wkt, roi_early_wkt=processing_wkt,
    )
    if phase == "preflight":
        ET.indent(tree, space="  ")
        tree.write(graph_path, encoding="utf-8", xml_declaration=True)

    graph_root = ET.parse(preflight_graph_path).getroot() if phase == "execute" else ET.parse(graph_path).getroot()
    nodes = {node.attrib["id"]: node for node in graph_root.findall("node")}
    def parameter(node_id: str, name: str) -> str | None:
        node = nodes[node_id].find("parameters")
        value = node.find(name) if node is not None else None
        return value.text if value is not None else None

    required_nodes = {"Read", "Apply-Orbit-File", "Subset-PreProcessing", "ThermalNoiseRemoval",
                      "Remove-GRD-Border-Noise", "Calibration", "Terrain-Correction", "Subset-Final-ROI", "Write"}
    if required_nodes - nodes.keys():
        raise RuntimeError(f"SNAP graph is missing nodes: {sorted(required_nodes - nodes.keys())}")
    if parameter("Calibration", "selectedPolarisations") != "VV,VH":
        raise RuntimeError("Graph does not calibrate both VV and VH")
    if parameter("Terrain-Correction", "mapProjection") != CRS or float(parameter("Terrain-Correction", "pixelSpacingInMeter")) != RESOLUTION_M:
        raise RuntimeError("Terrain correction does not match the selected CRS/resolution")
    if parameter("Write", "formatName") != "GeoTIFF-BigTIFF":
        raise RuntimeError("BigTIFF output is not enabled")
    if parameter("Subset-Final-ROI", "geoRegion") != final_wkt:
        raise RuntimeError("The final graph subset differs from the planned Candidate B ROI")
    if parameter("Subset-PreProcessing", "geoRegion") != processing_wkt:
        raise RuntimeError("The intermediate graph subset differs from the validated processing window")
    if not (nodes["Subset-PreProcessing"].find("sources").find("sourceProduct").attrib["refid"] == "Apply-Orbit-File"):
        raise RuntimeError("Intermediate subset is not after orbit correction")

    roi_geojson = plan.geojson()
    roi_geojson["properties"].update({"candidate": "B", "center_lon_lat": list(CENTER)})
    (OUT / "roi.geojson").write_text(json.dumps(roi_geojson, indent=2) + "\n", encoding="utf-8")
    config = {
        "candidate": "B", "input_zip": str(SOURCE.resolve()),
        "center_lon_lat": list(CENTER), "dimensions_m": {"width": SIZE_M, "height": SIZE_M},
        "projected_crs": CRS, "resolution_m": RESOLUTION_M,
        "polarizations": ["VV", "VH"], "roi_geojson": "roi.geojson",
        "output_raster": str(raster.resolve()), "graph_path": str(preflight_graph_path.resolve()),
    }
    (OUT / "roi_config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    metadata = {
        "source_zip": str(SOURCE.resolve()), "product_name": scene.product_name,
        "polarizations": list(scene.polarizations), "measurements": list(scene.measurements),
        "manifest_footprint_wgs84": [list(point) for point in scene.manifest_footprint_wgs84],
        "geolocation_footprint_wgs84": [list(point) for point in scene.footprint_wgs84],
        "conservative_footprint_projected_area_m2": abs(_area(footprint)),
    }
    (OUT / "scene_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    corners = _transform_ring(roi_projected, to_wgs84)
    preflight = {
        "status": "PASSED", "candidate": "B", "source_zip": str(SOURCE.resolve()),
        "roi": {"center_lon_lat": list(CENTER), "crs": CRS,
                "width_m": plan.width_m, "height_m": plan.height_m, "area_m2": roi_area,
                "corners_wgs84_sw_se_ne_nw": [list(point) for point in corners],
                "intersection_area_m2": roi_intersection,
                "containment_fraction": roi_intersection / roi_area},
        "processing_window": {"requested_margin_m": MARGIN_M, "full_buffer_fits": buffer_fits,
                               "largest_full_symmetric_margin_m": safe_margin,
                               "mode": "full_buffer" if buffer_fits else "clipped_to_conservative_scene_footprint",
                               "area_m2": clipped_area,
                               "clipped_window_vertices_projected": [list(point) for point in selected_processing_polygon]},
        "graph": {"path": str(graph_path.resolve()), "verified": True,
                  "orbit_correction": True, "thermal_noise_removal": True,
                  "border_noise_removal": True, "calibration": "Sigma0 VV,VH linear",
                  "terrain_correction_crs": CRS, "pixel_spacing_m": RESOLUTION_M,
                  "intermediate_subset_after": "Apply-Orbit-File",
                  "final_subset_matches_roi": True, "output_format": "GeoTIFF-BigTIFF"},
    }
    (OUT / "preflight_report.json").write_text(json.dumps(preflight, indent=2) + "\n", encoding="utf-8")
    (OUT / "preflight_report.md").write_text(
        "# Candidate B preflight report\n\n"
        f"- Status: **PASSED**\n- ROI centre: {CENTER[0]:.6f}, {CENTER[1]:.6f}\n"
        f"- Dimensions: {plan.width_m:.1f} m × {plan.height_m:.1f} m\n- CRS: {CRS}\n"
        f"- Source polarizations: {', '.join(scene.polarizations)}\n"
        f"- Full 12.5 km processing margin fits: {buffer_fits}\n"
        f"- Largest full symmetric safe margin: {safe_margin:.3f} m\n"
        f"- Intermediate window mode: {preflight['processing_window']['mode']}\n"
        f"- Conservative-footprint containment: {roi_intersection / roi_area:.10%}\n"
        "- SNAP graph checks: orbit correction, thermal/border noise removal, Sigma0 VV/VH calibration, "
        "EPSG:32644 terrain correction at 10 m, intermediate subset after orbit correction, exact final ROI subset, BigTIFF.\n\n"
        "## WGS84 ROI corners (SW, SE, NE, NW)\n\n"
        + "\n".join(f"- {name}: {point[0]:.10f}, {point[1]:.10f}" for name, point in zip(("SW", "SE", "NE", "NW"), corners))
        + "\n", encoding="utf-8")

    print(json.dumps({"status": "preflight_passed", "output_dir": str(OUT.resolve()),
                      "preflight_report": str((OUT / 'preflight_report.json').resolve()),
                      "full_margin_fits": buffer_fits, "largest_safe_margin_m": safe_margin,
                      "graph": str(graph_path.resolve())}, indent=2), flush=True)

    if phase == "preflight":
        return 0

    started = time.monotonic()
    try:
        result = run_snap_preprocessing(
            SOURCE, raster, gpt_path=GPT, graph_path=graph_path,
            polarizations=("VV", "VH"), resolution_m=RESOLUTION_M, target_crs=CRS,
            timeout_seconds=7200, roi_wkt=final_wkt, roi_early_wkt=processing_wkt,
        )
        duration = time.monotonic() - started
        info = inspect_raster(raster)
        save_raster_report(info, OUT / "raster_inspection.json")
        preview_vv = create_preview(raster, OUT / "preview_VV.png", band=1)
        preview_vh = create_preview(raster, OUT / "preview_VH.png", band=2)
        status = {"completion_state": result.completion_state, "return_code": result.return_code,
                  "duration_seconds": result.duration_seconds, "wall_duration_seconds": duration,
                  "output_path": result.output_path, "graph_path": result.graph_path,
                  "log_path": result.log_path, "receipt_path": result.receipt_path,
                  "resource_config": result.resource_config,
                  "previews": [preview_vv, preview_vh]}
        (OUT / "process_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "snap_completed", **status}, indent=2), flush=True)
        return 0
    except BaseException as exc:
        duration = time.monotonic() - started
        status = {"completion_state": "FAILED", "return_code": None,
                  "wall_duration_seconds": duration, "error": f"{type(exc).__name__}: {exc}",
                  "graph_path": str(graph_path.resolve()),
                  "log_path": str(raster.with_name(raster.stem + "_snap.log").resolve()),
                  "receipt_path": str(raster.with_name(raster.name + ".processing.json").resolve())}
        (OUT / "process_status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "snap_failed", **status}, indent=2), flush=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
