"""Timestamped copies of data-folder files, taken before anything replaces them."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from familykg.paths import backups_dir, base_path, data_dir, edits_path

KEEP = 20


def backup_file(path: Path, data: Path | None = None, keep: int = KEEP) -> Path | None:
    """Copy ``path`` into the data folder's backups/. None when there is nothing to copy."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    folder = backups_dir(data)
    folder.mkdir(parents=True, exist_ok=True)
    existing = sorted(folder.glob(f"{path.stem}-*{path.suffix}"))
    # Skip the copy when the newest one is already identical.
    if existing and existing[-1].read_bytes() == path.read_bytes():
        return existing[-1]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = folder / f"{path.stem}-{stamp}{path.suffix}"
    shutil.copy2(path, target)
    existing = sorted(folder.glob(f"{path.stem}-*{path.suffix}"))
    for old in existing[:-keep]:
        old.unlink()
    return target


def backup_data(data: Path | None = None) -> list[Path]:
    data = data or data_dir()
    made = [backup_file(path, data) for path in (base_path(data), edits_path(data))]
    return [path for path in made if path is not None]
