"""Offline-only helpers for building a new maintenance copy of an AD database."""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path


@contextmanager
def staged_copy(source: Path, output: Path):
    """Read from a consistent SQLite snapshot. Publish only a complete new file."""
    sidecars = ("-wal", "-shm", "-journal")
    if output.name.endswith(sidecars) or any(Path(str(output) + ext).exists() for ext in sidecars):
        raise FileExistsError(f"Undvik namn som hör till en SQLite-journal: {output}")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Välj en ny fil för arbetskopian: {output}")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".adfall-import-") as tmp:
        staged = Path(tmp) / "copy.db"
        with closing(sqlite3.connect(staged)) as conn:
            uri = source.resolve(strict=True).as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as original:
                original.backup(conn)
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                conn.execute("BEGIN")
                yield conn
            reindex = conn.total_changes and conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name IN "
                "('domar_fts','domar_sfs','laws_fts','forarbeten_fts','document_index')"
            ).fetchone()
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Arbetskopian klarade inte SQLite-kontrollen")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Arbetskopian har ogiltiga referenser")

        # External-content FTS and SFS indexes have no automatic update triggers.
        if reindex:
            from optimize_database import optimize_database
            optimize_database(staged)
        staged.chmod(0o600)
        os.link(staged, output)  # Atomic, fails if another writer got there first.


def maintenance_copy():
    parser = argparse.ArgumentParser(description="Bygg en separat arbetskopia för granskning.")
    parser.add_argument("--source", type=Path, default=os.environ.get("ADFALL_DB_PATH", "arbetsdomstolen.db"),
                        help="Befintlig databas, öppnas skrivskyddat")
    parser.add_argument("--output", required=True, type=Path, help="Ny databasfil som inte redan finns")
    args = parser.parse_args()
    return staged_copy(args.source.expanduser(), args.output.expanduser())


def insert_cases(conn, cases):
    """Never replace a row, even when the incoming title or date differs."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(domar)")}
    with_source = {"source_name", "source_ref"} <= columns
    extra_columns = ", source_name, source_ref" if with_source else ""
    extra_values = ", 'arbetsdomstolen.se', :url" if with_source else ""
    rows = (dict(name=name, date=date, title=title, url="https://arbetsdomstolen.se" + path,
                 cited=cited, anonymous=anonymous)
            for name, date, title, path, cited, anonymous in cases)
    return conn.executemany(f"""
        INSERT INTO domar (malnummer, datum, titel, url, refererad, anonymiserad{extra_columns})
        SELECT :name, :date, :title, :url, :cited, :anonymous{extra_values}
        WHERE NOT EXISTS (SELECT 1 FROM domar WHERE malnummer = :name)
    """, rows).rowcount


def fill_missing_details(conn, name, details):
    """Fill absent fields only. An incomplete scrape must never erase reviewed text."""
    changed = False
    for field in ("parter", "sammanfattning", "lagrum", "rattsfragor", "domslut", "pdf_path"):
        value = details.get(field)
        if value and value.strip():
            result = conn.execute(
                f"UPDATE domar SET {field} = ? WHERE malnummer = ? "
                f"AND ({field} IS NULL OR {field} = '')",
                (value, name),
            )
            changed |= result.rowcount > 0
    return changed
