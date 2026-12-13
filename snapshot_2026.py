"""Verified public supplement to the 1993-2025 database. No runtime network calls."""

from __future__ import annotations

import hashlib
import json
import lzma
import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from case_text import read_case_text

SUPPLEMENT = Path(__file__).with_name("ad_2026.json.xz")
SHA256 = "cea0e1f22bbe7dddf35464eba5170a4cff8960a25eab99325623e1f80aa1ff5a"
SOURCE = "https://arbetsdomstolen.se/"


def load_cases(path: Path) -> list[dict]:
    compressed = path.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != SHA256:
        raise ValueError("Invalid 2026 supplement checksum")
    cases = json.loads(lzma.decompress(compressed))
    if len(cases) != 77 or len({r["url"] for r in cases}) != 77:
        raise ValueError("Incomplete 2026 supplement")
    for number, row in enumerate(cases, 1):
        name = f"AD 2026 nr {number}"
        if (row["malnummer"] != name or date.fromisoformat(row["datum"]).year != 2026
                or not row["url"].startswith(SOURCE + "sv/meddelade-domar/2026/")):
            raise ValueError(f"Incorrect metadata for {name}")
        text = row["fulltext"]
        if not text:
            if row["source_ref"] != row["url"] or row["source_pages"]:
                raise ValueError(f"Incorrect metadata-only entry for {name}")
            continue
        if (not row["source_ref"].startswith(SOURCE + "media/")
                or text.count("\f") != row["source_pages"]
                or not re.search(rf"\b{name}\b", text[:150])
                or row["datum"] not in text[:5500]
                or re.search(r"@(?!(?:dom|arbetsdomstolen)\.se\b)", text, re.I)):
            raise ValueError(f"Incorrect or unfiltered text for {name}")
        for section in ("domskäl", "domslut"):
            part = read_case_text(text, section)
            if not part["fulltext"] or part.get("document_type") != row["document_type"]:
                raise ValueError(f"Invalid {section} for {name}")
    if sum(bool(r["fulltext"]) for r in cases) != 41:
        raise ValueError("Incorrect number of full texts")
    return cases


def add_cases(staged: Path) -> None:
    """Only for a new staging file. Never silently replace an existing case."""
    cases = load_cases(SUPPLEMENT)
    with closing(sqlite3.connect(staged)) as conn, conn:
        conn.execute("BEGIN")
        for field in ("docket TEXT", "document_type TEXT", "source_date TEXT",
                      "source_pages INTEGER", "source_pdf_sha256 TEXT", "redacted_emails INTEGER"):
            conn.execute(f"ALTER TABLE domar ADD COLUMN {field}")
        conn.executemany(
            """INSERT INTO domar
                (malnummer, datum, titel, url, sammanfattning, lagrum, refererad, anonymiserad,
                 fulltext, source_name, source_ref, docket, document_type, source_date,
                 source_pages, source_pdf_sha256, redacted_emails)
               VALUES
                (:malnummer, :datum, :titel, :url, :sammanfattning, :lagrum, :refererad, :anonymiserad,
                 :fulltext, :source_name, :source_ref, :docket, :document_type, :source_date,
                 :source_pages, :source_pdf_sha256, :redacted_emails)""", cases,
        )
        # The snapshot has a UNIQUE constraint on malnummer with the same collation.
        conn.execute("DROP INDEX IF EXISTS idx_malnummer")
