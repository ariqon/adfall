#!/usr/bin/env python3
"""Fyll endast tomma fulltexter från lokala, identifierade domar."""

import re
from pathlib import Path

from maintenance import maintenance_copy

PDF_DIR = Path("pdfs")


def pdf_path_for(malnummer):
    if not re.fullmatch(r"AD \d{4} nr \d+", malnummer):
        raise ValueError("Ogiltigt AD-nummer")
    return PDF_DIR / (malnummer.replace(" ", "_") + ".pdf")


def verified_pages(pdf, malnummer, expected_pages=None):
    """Reject partial scans, title mismatches and unexpected page counts."""
    if not pdf.pages or (expected_pages is not None and len(pdf.pages) != expected_pages):
        raise ValueError("Fel sidantal")
    pages = []
    for page in pdf.pages:
        text = page.extract_text()
        if not text or not text.strip():
            raise ValueError("Sida utan text")
        pages.append(text)
    header = " ".join(pages[0].split())[:300]
    _, year, _, number = malnummer.split()
    ref = rf"\b(?:AD {year} nr {number}|(?:Dom|Beslut) nr {number}/(?:{year}|{year[2:]}))\b"
    if "ARBETSDOMSTOLEN" not in header.upper() or not re.search(ref, header, re.I):
        raise ValueError("Fel AD-nummer på första sidan")
    return "\n\n".join(pages)


def extract_text_from_pdf(path, malnummer, expected_pages=None):
    import pdfplumber

    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("Ogiltig PDF")
        stream.seek(0)
        with pdfplumber.open(stream) as pdf:
            return verified_pages(pdf, malnummer, expected_pages)


def extract_missing(conn):
    columns = {row[1] for row in conn.execute("PRAGMA table_info(domar)")}
    count = "source_pages" if "source_pages" in columns else "NULL"
    cases = conn.execute(f"""
        SELECT id, malnummer, pdf_path, {count} FROM domar
        WHERE pdf_path IS NOT NULL AND pdf_path != ''
          AND (fulltext IS NULL OR fulltext = '')
          AND substr(malnummer, 4, 4) BETWEEN '2011' AND '2025'
          AND source_name = 'arbetsdomstolen.se'
        ORDER BY datum DESC
    """).fetchall()

    added = 0
    for case_id, name, stored_path, expected_pages in cases:
        path = pdf_path_for(name)
        if path != Path(stored_path) or path.is_symlink() or PDF_DIR.is_symlink():
            print(f"{name} har oväntad PDF-sökväg, hoppar över")
            continue
        try:
            text = extract_text_from_pdf(path, name, expected_pages)
        except (OSError, ValueError) as exc:
            print(f"{name} hoppades över. {exc}")
            continue
        added += conn.execute("""
            UPDATE domar SET fulltext = ? WHERE id = ? AND (fulltext IS NULL OR fulltext = '')
        """, (text, case_id)).rowcount
    return added


if __name__ == "__main__":
    with maintenance_copy() as conn:
        added = extract_missing(conn)
    print(f"Lade till {added} kontrollerade fulltexter i arbetskopian.")
