from __future__ import annotations

import re
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


_PRODUCT_RE = re.compile(
    r"(?P<mission>S1[ABCD])_(?P<mode>[A-Z]{2})_(?P<product>GRD[HFM])_(?P<class>1S[A-Z]{2})_"
    r"(?P<start>\d{8}T\d{6})_(?P<stop>\d{8}T\d{6})",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SatelliteInput:
    path: str
    kind: str
    valid: bool
    product_name: str
    mission: str | None = None
    acquisition_start_utc: str | None = None
    acquisition_stop_utc: str | None = None
    manifest_member: str | None = None
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        result = asdict(self)
        result["notes"] = list(self.notes)
        return result


def _parse_product_name(name: str) -> tuple[str | None, str | None, str | None]:
    match = _PRODUCT_RE.search(name)
    if not match:
        return None, None, None
    return (
        match.group("mission").upper(),
        match.group("start"),
        match.group("stop"),
    )


def inspect_satellite_input(path: str | Path) -> SatelliteInput:
    """Identify a Sentinel-1 SAFE folder, SAFE ZIP, or GeoTIFF without modifying it."""
    source = Path(path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(f"Input does not exist: {source}")

    if source.is_dir():
        if source.name.lower().endswith(".safe"):
            manifest = source / "manifest.safe"
            mission, start, stop = _parse_product_name(source.name)
            notes: list[str] = []
            valid = manifest.is_file()
            if not valid:
                notes.append("SAFE directory is missing manifest.safe")
            if not mission:
                notes.append("Folder name does not match a standard Sentinel-1 product name")
            return SatelliteInput(
                path=str(source),
                kind="sentinel1_safe",
                valid=valid,
                product_name=source.name,
                mission=mission,
                acquisition_start_utc=start,
                acquisition_stop_utc=stop,
                manifest_member="manifest.safe" if manifest.is_file() else None,
                notes=tuple(notes),
            )
        raise ValueError(f"Unsupported directory input (expected a .SAFE directory): {source}")

    suffix = source.suffix.lower()
    if suffix == ".zip":
        if not zipfile.is_zipfile(source):
            return SatelliteInput(
                path=str(source), kind="sentinel1_zip", valid=False,
                product_name=source.name, notes=("File extension is .zip but the file is not a valid ZIP archive",),
            )
        try:
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                manifest = next(
                    (name for name in names if name == "manifest.safe" or name.lower().endswith(".safe/manifest.safe")),
                    None,
                )
        except (OSError, zipfile.BadZipFile) as exc:
            return SatelliteInput(
                path=str(source), kind="sentinel1_zip", valid=False,
                product_name=source.name, notes=(f"ZIP inspection failed: {exc}",),
            )
        mission, start, stop = _parse_product_name(source.name)
        notes = [] if manifest else ["Archive does not contain manifest.safe; it may not be a Sentinel-1 SAFE product"]
        if not mission:
            notes.append("Archive filename does not match a standard Sentinel-1 product name")
        return SatelliteInput(
            path=str(source), kind="sentinel1_zip", valid=manifest is not None,
            product_name=source.name, mission=mission,
            acquisition_start_utc=start, acquisition_stop_utc=stop,
            manifest_member=manifest, notes=tuple(notes),
        )

    if suffix in {".tif", ".tiff"}:
        mission, start, stop = _parse_product_name(source.name)
        return SatelliteInput(
            path=str(source), kind="geotiff", valid=True,
            product_name=source.name, mission=mission,
            acquisition_start_utc=start, acquisition_stop_utc=stop,
            notes=("GeoTIFF accepted as a raster input; calibration/preprocessing status must be verified separately",),
        )

    raise ValueError(f"Unsupported input type: {source.suffix or '<no extension>'}")


def scan_satellite_inputs(root: str | Path) -> list[SatelliteInput]:
    """Find SAFE products, ZIP archives and TIFF rasters below a folder."""
    folder = Path(root).expanduser().resolve()
    if not folder.is_dir():
        raise NotADirectoryError(f"Input folder does not exist or is not a directory: {folder}")

    found: list[SatelliteInput] = []
    for candidate in sorted(folder.rglob("*")):
        if candidate.is_dir() and candidate.name.lower().endswith(".safe"):
            try:
                found.append(inspect_satellite_input(candidate))
            except (OSError, ValueError):
                continue
        elif candidate.is_file() and candidate.suffix.lower() in {".zip", ".tif", ".tiff"}:
            try:
                found.append(inspect_satellite_input(candidate))
            except (OSError, ValueError):
                continue
    # Remove TIFF files nested inside SAFE folders: they are internal product assets, not separate inputs.
    safe_roots = [Path(item.path) for item in found if item.kind == "sentinel1_safe"]
    found = [
        item for item in found
        if not (item.kind == "geotiff" and any(Path(item.path).is_relative_to(safe) for safe in safe_roots))
    ]
    return found
