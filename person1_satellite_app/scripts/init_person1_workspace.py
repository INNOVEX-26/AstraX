from __future__ import annotations

import argparse
from pathlib import Path

DIRECTORIES = (
    "data/satellite/raw",
    "data/satellite/processed",
    "data/dataset/LS-SSDD",
    "data/ais",
    "config",
    "ml/weights",
    "ml/configs",
    "outputs/detections",
    "outputs/evidence",
    "reports",
    "logs",
)


def initialize_workspace(project_root: Path) -> list[Path]:
    """Create required directories without deleting or replacing anything."""
    root = project_root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    for relative in DIRECTORIES:
        target = root / relative
        existed = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        if not existed:
            created.append(target)
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize Person 1 workspace folders")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.project_root.expanduser().resolve()
    created = initialize_workspace(root)
    print(f"Project root: {root}")
    if created:
        print("Created directories:")
        for path in created:
            print(f"  + {path.relative_to(root)}")
    else:
        print("All required directories already exist; no changes were needed.")
    print(f"Workspace ready: {len(DIRECTORIES)} required directories checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
