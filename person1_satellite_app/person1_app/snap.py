from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from pyproj import CRS

from .ingest import inspect_satellite_input


@dataclass(frozen=True)
class SnapRunResult:
    input_path: str
    output_path: str
    graph_path: str
    command: tuple[str, ...]
    return_code: int
    log_path: str


def find_gpt(explicit_path: str | Path | None = None) -> str:
    """Locate SNAP's Graph Processing Tool (gpt.exe/gpt)."""
    if explicit_path:
        candidate = Path(explicit_path).expanduser()
        if candidate.is_file():
            return str(candidate.resolve())
        raise FileNotFoundError(f"SNAP GPT executable was not found: {candidate}")

    on_path = shutil.which("gpt") or shutil.which("gpt.exe")
    if on_path:
        return on_path

    candidates = [
        Path(r"C:\Program Files\esa-snap\bin\gpt.exe"),
        Path(r"C:\Program Files\ESA SNAP\bin\gpt.exe"),
        Path(r"C:\Program Files\snap\bin\gpt.exe"),
        Path(r"C:\Program Files\Sentinel Application Platform\bin\gpt.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError(
        "SNAP GPT was not found. Install ESA SNAP and pass --gpt with the full path to gpt.exe, "
        "or add the SNAP bin directory to PATH."
    )


def build_grd_preprocessing_graph(
    input_path: str | Path,
    output_path: str | Path,
    polarizations: Sequence[str] = ("VV", "VH"),
    resolution_m: float = 20.0,
    target_crs: str = "EPSG:32644",
) -> ET.ElementTree:
    """Build a SNAP GRD graph: orbit, thermal noise, border noise, Sigma0 calibration, terrain correction, GeoTIFF.

    Sigma0 is kept in linear units (not converted to dB) for downstream detection.
    nodataValueAtSea is false so ocean pixels are retained.
    """
    source = Path(input_path).expanduser().resolve()
    destination = Path(output_path).expanduser().resolve()
    if resolution_m <= 0:
        raise ValueError("resolution_m must be positive")
    pols = [p.strip().upper() for p in polarizations if p.strip()]
    if not pols or any(p not in {"VV", "VH", "HH", "HV"} for p in pols):
        raise ValueError("polarizations must contain one or more of VV, VH, HH, HV")
    crs = CRS.from_user_input(target_crs)
    authority = crs.to_authority()
    if authority is None:
        raise ValueError(
            "SNAP Terrain-Correction requires an authority-coded CRS "
            "(for example EPSG:32644); the supplied CRS has no recognized authority code."
        )
    map_projection = f"{authority[0]}:{authority[1]}"

    graph = ET.Element("graph", {"id": "Person1_Sentinel1_GRD_Preprocessing"})
    ET.SubElement(graph, "version").text = "1.0"

    def node(node_id: str, operator: str, source_refs: Sequence[str], parameters: dict[str, str]) -> None:
        entry = ET.SubElement(graph, "node", {"id": node_id})
        ET.SubElement(entry, "operator").text = operator
        if source_refs:
            sources = ET.SubElement(entry, "sources")
            for ref in source_refs:
                ET.SubElement(sources, "sourceProduct", {"refid": ref})
        params = ET.SubElement(entry, "parameters")
        for key, value in parameters.items():
            ET.SubElement(params, key).text = value

    node("Read", "Read", [], {"file": str(source)})
    node(
        "Apply-Orbit-File", "Apply-Orbit-File", ["Read"],
        {"orbitType": "Sentinel Precise (Auto Download)", "polyDegree": "3", "continueOnFail": "false"},
    )
    node(
        "ThermalNoiseRemoval", "ThermalNoiseRemoval", ["Apply-Orbit-File"],
        {"removeThermalNoise": "true", "reIntroduceThermalNoise": "false", "selectedPolarisations": ""},
    )
    node("Remove-GRD-Border-Noise", "Remove-GRD-Border-Noise", ["ThermalNoiseRemoval"], {})
    node(
        "Calibration", "Calibration", ["Remove-GRD-Border-Noise"],
        {
            "auxFile": "Latest Auxiliary File",
            "externalAuxFile": "",
            "outputImageInComplex": "false",
            "outputImageScaleInDb": "false",
            "outputSigmaBand": "true",
            "outputGammaBand": "false",
            "outputBetaBand": "false",
            "selectedPolarisations": ",".join(pols),
        },
    )
    node(
        "Terrain-Correction", "Terrain-Correction", ["Calibration"],
        {
            "sourceBands": "",
            "demName": "SRTM 3Sec",
            "externalDEMFile": "",
            "externalDEMNoDataValue": "0.0",
            "externalDEMApplyEGM": "true",
            "demResamplingMethod": "BILINEAR_INTERPOLATION",
            "imgResamplingMethod": "BILINEAR_INTERPOLATION",
            "pixelSpacingInMeter": str(float(resolution_m)),
            "mapProjection": map_projection,
            "alignToStandardGrid": "false",
            "standardGridOriginX": "0.0",
            "standardGridOriginY": "0.0",
            "nodataValueAtSea": "false",
            "saveDEM": "false",
            "saveLatLon": "false",
            "saveIncidenceAngleFromEllipsoid": "false",
            "saveLocalIncidenceAngle": "false",
            "saveProjectedLocalIncidenceAngle": "false",
            "saveLayoverShadowMask": "false",
            "saveSelectedSourceBand": "true",
        },
    )
    node("Write", "Write", ["Terrain-Correction"], {"file": str(destination), "formatName": "GeoTIFF-BigTIFF"})
    return ET.ElementTree(graph)


def run_snap_preprocessing(
    input_path: str | Path,
    output_path: str | Path,
    gpt_path: str | Path | None = None,
    graph_path: str | Path | None = None,
    polarizations: Sequence[str] = ("VV", "VH"),
    resolution_m: float = 20.0,
    target_crs: str = "EPSG:32644",
    timeout_seconds: int = 7200,
) -> SnapRunResult:
    source = Path(input_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    info = inspect_satellite_input(source)
    if info.kind not in {"sentinel1_safe", "sentinel1_zip"} or not info.valid:
        raise ValueError("SNAP GRD preprocessing requires a valid Sentinel-1 SAFE directory or SAFE ZIP archive")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")

    executable = find_gpt(gpt_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if graph_path:
        graph_file = Path(graph_path).expanduser().resolve()
    else:
        graph_file = target.parent / f"{target.stem}_snap_graph.xml"
    graph_file.parent.mkdir(parents=True, exist_ok=True)
    graph = build_grd_preprocessing_graph(source, target, polarizations, resolution_m, target_crs)
    graph.write(graph_file, encoding="utf-8", xml_declaration=True)

    log_file = target.parent / f"{target.stem}_snap.log"
    command = [executable, str(graph_file)]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_seconds, check=False,
        )
        log_text = "COMMAND: " + subprocess.list2cmdline(command) + "\n\nSTDOUT:\n" + completed.stdout + "\nSTDERR:\n" + completed.stderr
        log_file.write_text(log_text, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        log_file.write_text(
            "SNAP timed out.\nSTDOUT:\n" + stdout + "\nSTDERR:\n" + stderr,
            encoding="utf-8", errors="replace",
        )
        raise TimeoutError(f"SNAP exceeded {timeout_seconds} seconds. See log: {log_file}") from exc

    if completed.returncode != 0:
        raise RuntimeError(f"SNAP failed with exit code {completed.returncode}. See log: {log_file}")
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"SNAP reported success but output GeoTIFF is missing or empty: {target}. See log: {log_file}")

    return SnapRunResult(
        input_path=str(source), output_path=str(target), graph_path=str(graph_file),
        command=tuple(command), return_code=completed.returncode, log_path=str(log_file),
    )
