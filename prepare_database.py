#!/usr/bin/env python3
"""Install the bundled SQLite snapshot once. Never replace a local database."""

from __future__ import annotations

import hashlib
import lzma
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from db_validation import validate_database
from optimize_database import DB_PATH, ROOT, optimize_database, verify_indexes
from snapshot_2026 import add_cases

ARCHIVE = ROOT / "arbetsdomstolen.db.xz"
# Hash the uncompressed base so renamed and recompressed copies get the supplement too.
BASE_SHA256 = "2e9a108d192edd85cb6f3d1d1a99e90104d9d78e4f44bbfff2461cd9060960ba"


def _check_existing(destination: Path) -> None:
    try:
        uri = destination.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Database failed SQLite quick_check")
            validate_database(conn)
    except (ValueError, sqlite3.Error) as exc:
        raise ValueError(
            f"Existing database was not changed ({exc}). Set ADFALL_DB_PATH to a new "
            "file, run prepare_database.py again and use the same path in your client."
        ) from exc


def prepare_database(archive: Path, destination: Path) -> bool:
    """Return True only when this process published the verified database."""
    if destination.is_symlink():
        raise FileExistsError(f"Destination is a symlink: {destination}")
    if destination.is_file():
        _check_existing(destination)
        return False
    if destination.exists():
        raise FileExistsError(f"Destination is not a regular file: {destination}")

    # Keep staging on the target filesystem. Hard-link publication is atomic
    # and fails safely if another process created the destination after our check.
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".adfall-") as tmp:
        staged = Path(tmp) / "snapshot.db"
        digest = hashlib.sha256()
        with lzma.open(archive, "rb") as source, staged.open("xb") as target:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
                target.write(chunk)
        if digest.hexdigest() == BASE_SHA256:
            add_cases(staged)
        elif archive.resolve() == ARCHIVE.resolve():
            raise ValueError("Invalid bundled base checksum")
        optimize_database(staged)
        # Reclaim pages only on the unpublished copy. VACUUM may change
        # implicit rowids, so compare every FTS index with its source again.
        with closing(sqlite3.connect(staged)) as conn:
            conn.execute("PRAGMA page_size=8192")
            conn.execute("VACUUM")
            verify_indexes(conn)
            validate_database(conn)
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Invalid compacted snapshot")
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
        print(f"Verified and kept existing {DB_PATH}")


if __name__ == "__main__":
    main()
