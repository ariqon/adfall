#!/usr/bin/env python3
"""Install the bundled SQLite snapshot once. Never replace a local database."""

from __future__ import annotations

import lzma
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

from optimize_database import DB_PATH, ROOT, optimize_database

ARCHIVE = ROOT / "arbetsdomstolen.db.xz"


def prepare_database(archive: Path, destination: Path) -> bool:
    """Return True only when this process published the verified database."""
    if destination.is_file():
        return False
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Destination is not a regular file: {destination}")

    # Keep staging on the target filesystem. Hard-link publication is atomic
    # and fails safely if another process created the destination after our check.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".adfall-") as tmp:
        staged = Path(tmp) / "snapshot.db"
        with lzma.open(archive, "rb") as source, staged.open("xb") as target:
            shutil.copyfileobj(source, target)
        optimize_database(staged)
        os.link(staged, destination)
    return True


def main() -> None:
    try:
        installed = prepare_database(ARCHIVE, DB_PATH)
    except (OSError, EOFError, lzma.LZMAError, ValueError, sqlite3.Error) as exc:
        raise SystemExit(f"Could not prepare {DB_PATH}: {exc}") from exc
    if installed:
        print(f"Installed and indexed {DB_PATH}")
    else:
        print(f"Kept existing {DB_PATH}. To rebuild indexes, run python optimize_database.py.")


if __name__ == "__main__":
    main()
