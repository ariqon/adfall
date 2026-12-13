"""Read-only checks shared by the installer and the running service."""

from __future__ import annotations

import os
import re
import sqlite3

from document_pages import validate_document_index


LATEST_CASE_DATE = "2026-12-04"
# Share the same explicit names across the SQLite indexer and tool lookups.
LAW_ALIASES = {
    name: sfs
    for sfs, names in {
        "1982:80": ("las", "anställningsskyddslagen", "lagen om anställningsskydd"),
        "1976:580": ("mbl", "medbestämmandelagen", "lagen om medbestämmande i arbetslivet"),
        "1974:371": ("lra", "arbetstvistlagen", "lagen om rättegången i arbetstvister"),
        "1994:260": ("loa", "lagen om offentlig anställning"),
        "1977:480": ("seml", "semesterlagen"),
        "1982:673": ("atl", "arbetstidslagen"),
        "1977:1160": ("aml", "arbetsmiljölagen"),
        "2008:567": ("diskl", "diskrimineringslagen"),
        "1995:584": ("fll", "föräldraledighetslagen"),
        "2021:890": ("visselblåsarlagen", "lagen om skydd för personer som rapporterar om missförhållanden"),
    }.items()
    for name in names
}
# These four links require name matching. Earlier indexes omitted them.
REQUIRED_REFERENCES = (
    ("AD 2020 nr 53", "2008:567"),
    ("AD 2020 nr 53", "1995:584"),
    ("AD 2021 nr 27", "2008:567"),
    ("AD 2022 nr 4", "1995:584"),
)


def _validate_snapshot(conn: sqlite3.Connection, latest: str) -> None:
    if latest != LATEST_CASE_DATE:
        raise ValueError(f"Expected bundled coverage through {LATEST_CASE_DATE}, found {latest}")
    counts = tuple(conn.execute("""
        SELECT (SELECT count(*) FROM domar),
               (SELECT count(*) FROM domar WHERE fulltext IS NOT NULL AND fulltext != ''),
               (SELECT count(*) FROM laws),
               (SELECT count(*) FROM forarbeten), (SELECT count(*) FROM law_forarbeten)
    """).fetchone())
    if counts != (2671, 594, 7, 150, 176):
        raise ValueError("Incomplete bundled database")
    if conn.execute("SELECT count(*) FROM domar_sfs").fetchone()[0] != 302:
        raise ValueError("Incomplete domar_sfs index. Rebuild with optimize_database.py")
    # Check the supplement using the date index. Do not fetch any texts.
    recent = tuple(conn.execute("""
        SELECT count(*), count(fulltext), count(DISTINCT source_pdf_sha256)
        FROM domar WHERE datum >= '2026-01-01' AND malnummer GLOB 'AD 2026 nr *'
    """).fetchone())
    if recent != (77, 41, 41):
        raise ValueError("Missing or incomplete 2026 supplement")
    for case, sfs in REQUIRED_REFERENCES:
        if not conn.execute("""
            SELECT 1 FROM domar d JOIN domar_sfs s ON d.id = s.case_id
            WHERE d.malnummer = ? AND s.sfs = ?
        """, (case, sfs)).fetchone():
            raise ValueError("Outdated domar_sfs index. Rebuild with optimize_database.py")


def validate_database(conn: sqlite3.Connection) -> dict[str, str]:
    """Probe the serving schema, indexes and snapshot without rebuilding anything."""
    for table, key, term, columns in (
        ("domar", "id", "AD", "malnummer, datum, refererad, anonymiserad, lagrum, titel, "
         "parter, sammanfattning, rattsfragor, domslut, url, fulltext, source_name, source_ref"),
        ("laws", "rowid", "lag", "sfs, title, source_name, source_ref, url, fulltext"),
        ("forarbeten", "rowid", "prop", "doc_id, doc_type, title, source_name, source_ref, url, fulltext"),
    ):
        index = f"{table}_fts"
        conn.execute(f"SELECT {columns} FROM {table} LIMIT 0")
        row = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (index,)).fetchone()
        if not row or re.search(r"""\bdetail\s*=\s*['"]?(none|column)\b""", row[0], re.I):
            raise ValueError(f"Missing positional index {index}. Rebuild with optimize_database.py")
        if not conn.execute(
            f"SELECT 1 FROM {index} JOIN {table} ON {table}.{key}={index}.rowid "
            f"WHERE {index} MATCH ? LIMIT 1", (term,)
        ).fetchone():
            raise ValueError(f"Search index unavailable: {index}")
    if not conn.execute("SELECT doc_id, sfs, ref_label, ref_url FROM law_forarbeten LIMIT 1").fetchone():
        raise ValueError("Missing linked documents")
    if not conn.execute("""
        SELECT s.sfs FROM domar_sfs s JOIN domar d ON d.id = s.case_id LIMIT 1
    """).fetchone():
        raise ValueError("Missing law reference index entries")
    latest = conn.execute("SELECT max(datum) FROM domar").fetchone()[0]
    if not latest:
        raise ValueError("Missing coverage")
    validate_document_index(conn)
    if os.environ.get("ADFALL_ALLOW_CUSTOM_DB") != "1":
        _validate_snapshot(conn, latest)
    return {"latest_case_date": latest, "case_index": "full"}
