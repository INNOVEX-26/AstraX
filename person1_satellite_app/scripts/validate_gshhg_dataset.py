"""Verify the downloaded GSHHG archive CRC and read every Level-1 shapefile geometry."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import shapefile


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--shapefile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite GSHHG validation report: {args.output}")
    with ZipFile(args.archive) as archive:
        corrupt_member = archive.testzip()
    if corrupt_member:
        raise RuntimeError(f"GSHHG ZIP CRC failure in {corrupt_member}")
    stem = args.shapefile.with_suffix("")
    components = {suffix: Path(str(stem) + suffix) for suffix in (".shp", ".shx", ".dbf", ".prj")}
    missing = [str(path) for path in components.values() if not path.is_file() or path.stat().st_size == 0]
    if missing:
        raise FileNotFoundError(f"GSHHG Level-1 shapefile components missing or empty: {missing}")
    reader = shapefile.Reader(str(args.shapefile))
    expected = len(reader)
    readable = 0
    for geometry in reader.iterShapes():
        if not geometry.points:
            raise RuntimeError(f"Empty geometry in record {readable}")
        readable += 1
    if readable != expected:
        raise RuntimeError(f"Shapefile count changed while reading: index={expected}, readable={readable}")
    result = {"archive": str(args.archive.resolve()), "archive_bytes": args.archive.stat().st_size,
              "archive_sha256": sha256(args.archive), "zip_crc_test": "passed",
              "shapefile": str(args.shapefile.resolve()), "shapefile_shape_type": reader.shapeTypeName,
              "feature_count": expected, "fully_read_geometry_count": readable,
              "required_components": {suffix: {"path": str(path.resolve()), "bytes": path.stat().st_size}
                                      for suffix, path in components.items()},
              "dataset": {"name": "GSHHG", "version": "2.3.7", "resolution": "high (h)",
                          "hierarchy_level": 1, "attribution_release": "2017",
                          "license": "GNU Lesser General Public License (LGPL)"}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output.resolve()), "zip_crc_test": "passed",
                      "feature_count": expected, "fully_read_geometry_count": readable}, indent=2))
    reader.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
