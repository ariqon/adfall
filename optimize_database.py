#!/usr/bin/env python3
"""Create search indexes for the Arbetsdomstolen SQLite database."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from db_validation import LAW_ALIASES
from document_pages import build_document_index


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("ADFALL_DB_PATH", ROOT / "arbetsdomstolen.db")).expanduser()


def validate_schema(conn: sqlite3.Connection) -> None:
    """Check the columns used by the server before making any changes."""
    for query in (
        "SELECT id, malnummer, datum, titel, url, sammanfattning, parter, lagrum, "
        "rattsfragor, domslut, refererad, anonymiserad, fulltext FROM domar",
        "SELECT sfs, title, url, fulltext, source_name, source_ref FROM laws",
        "SELECT doc_id, doc_type, title, url, fulltext, source_name, source_ref FROM forarbeten",
        "SELECT sfs, doc_id, ref_label, ref_url FROM law_forarbeten",
    ):
        if conn.execute(query + " LIMIT 1").fetchone() is None:
            raise ValueError(f"Empty table: {query.split()[-1]}")
    if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("Database failed SQLite quick_check")


def verify_indexes(conn: sqlite3.Connection) -> None:
    """rank=1 compares each external-content index to the actual text."""
    for table in ("domar_fts", "laws_fts", "forarbeten_fts"):
        conn.execute(f"INSERT INTO {table}({table}, rank) VALUES('integrity-check', 1)")
    actual = {tuple(row) for row in conn.execute("SELECT sfs, case_id FROM domar_sfs")}
    if actual != set(_law_references(conn)):
        raise ValueError("domar_sfs is inconsistent with lagrum")


def _law_references(conn: sqlite3.Connection):
    """Derive references from lagrum only. Keep explicit SFS numbers authoritative."""
    names = "|".join(re.escape(name) for name in LAW_ALIASES)
    pattern = re.compile(rf"\b(?:{names})\b(?!\s*\(\d{{4}}\s*:\s*\d+\))")
    for case_id, wording in conn.execute("SELECT id, lagrum FROM domar WHERE lagrum IS NOT NULL"):
        text = " ".join(wording.casefold().split())
        refs = {f"{y}:{n}" for y, n in re.findall(r"\b(\d{4})\s*:\s*(\d+)\b", text)}
        refs.update(LAW_ALIASES[name] for name in pattern.findall(text))
        for ref in sorted(refs):
            yield ref, case_id


def _index_law_references(conn: sqlite3.Connection) -> None:
    """Index explicit references from lagrum only. Preserve the source wording."""
    conn.execute("DROP TABLE IF EXISTS domar_sfs")
    conn.execute("""CREATE TABLE domar_sfs (
        sfs TEXT NOT NULL, case_id INTEGER NOT NULL,
        PRIMARY KEY (sfs, case_id)
    ) WITHOUT ROWID""")
    conn.executemany("INSERT INTO domar_sfs VALUES(?, ?)", _law_references(conn))


def optimize_database(path: Path) -> None:
    """Commit only after the new indexes pass verification."""
    uri = path.absolute().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as conn, conn:
        validate_schema(conn)
        conn.executescript(
            """
            BEGIN IMMEDIATE;
            DROP TABLE IF EXISTS domar_fts;
            DROP TABLE IF EXISTS laws_fts;
            DROP TABLE IF EXISTS forarbeten_fts;

            CREATE INDEX IF NOT EXISTS idx_domar_datum_malnummer
                ON domar(datum DESC, malnummer DESC);

            CREATE INDEX IF NOT EXISTS idx_domar_malnummer_nocase
                ON domar(malnummer COLLATE NOCASE);

            CREATE INDEX IF NOT EXISTS idx_domar_refererad_datum
                ON domar(refererad, datum DESC, malnummer DESC);

            CREATE INDEX IF NOT EXISTS idx_domar_anonymiserad_datum
                ON domar(anonymiserad, datum DESC, malnummer DESC);

            CREATE INDEX IF NOT EXISTS idx_domar_with_text
                ON domar(datum) WHERE fulltext IS NOT NULL AND fulltext != '';

            CREATE INDEX IF NOT EXISTS idx_forarbeten_doc_type
                ON forarbeten(doc_type);

            CREATE VIRTUAL TABLE IF NOT EXISTS domar_fts USING fts5(
                malnummer,
                titel,
                sammanfattning,
                parter,
                lagrum,
                rattsfragor,
                domslut,
                fulltext,
                content='domar',
                content_rowid='id',
                detail=full,
                tokenize='unicode61 remove_diacritics 2'
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS laws_fts USING fts5(
                sfs,
                title,
                fulltext,
                content='laws',
                content_rowid='rowid',
                detail=full,
                tokenize='unicode61 remove_diacritics 2'
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS forarbeten_fts USING fts5(
                doc_id,
                doc_type,
                title,
                fulltext,
                content='forarbeten',
                content_rowid='rowid',
                detail=full,
                tokenize='unicode61 remove_diacritics 2'
            );

            INSERT INTO domar_fts(domar_fts) VALUES('rebuild');
            INSERT INTO laws_fts(laws_fts) VALUES('rebuild');
            INSERT INTO forarbeten_fts(forarbeten_fts) VALUES('rebuild');

            INSERT INTO domar_fts(domar_fts) VALUES('optimize');
            INSERT INTO laws_fts(laws_fts) VALUES('optimize');
            INSERT INTO forarbeten_fts(forarbeten_fts) VALUES('optimize');

            ANALYZE;
            PRAGMA optimize;
            """
        )
        _index_law_references(conn)
        build_document_index(conn)
        verify_indexes(conn)


def main() -> None:
    if not DB_PATH.is_file():
        raise SystemExit(f"Database not found: {DB_PATH}")
    optimize_database(DB_PATH)
    print(f"Optimized {DB_PATH}")


if __name__ == "__main__":
    main()
