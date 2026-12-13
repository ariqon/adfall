"""Read-only Adfall queries. Importable without loading an MCP client or server."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from case_text import read_case_text
from db_validation import LAW_ALIASES, validate_database
from document_pages import document_page
from response_limits import MAX_RESULTS, fit_page, page_size, result_page
from runtime_support import install_sqlite_timeout

ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT / "arbetsdomstolen.db"
SERVER_NAME = "adfall"
RELEASE = "0.3.1"
ARCHIVE_NOTICE = (
    "Historiskt urval. Medföljande AD-arkiv till 2026-12-04. 41 av 77 poster för 2026 har fulltext. "
    "Kontrollera original, datum och gällande lagtext. Utebliven träff utesluter inte praxis."
)

if os.environ.get("ADFALL_ALLOW_CUSTOM_DB") == "1":
    ARCHIVE_NOTICE = "Egen databas. Kontrollera datum och omfattning med database_stats samt originalkällorna."
DEFAULT_TEXT_CHARS = 6000
MAX_QUERY_CHARS = 512
MAX_QUERY_TERMS = 32


def _checked(value: str) -> str:
    if len(value) > MAX_QUERY_CHARS or "\x00" in value:
        raise ValueError("Use at most 512 characters and no NUL characters.")
    return value.strip()


def _db_path() -> Path:
    return Path(os.environ.get("ADFALL_DB_PATH", DEFAULT_DB_PATH)).expanduser().resolve()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    if not path.exists():
        raise FileNotFoundError("Run python prepare_database.py or set ADFALL_DB_PATH.")

    uri = f"file:{quote(path.as_posix(), safe='/:')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    install_sqlite_timeout(conn)
    conn.row_factory = sqlite3.Row
    return conn



def readiness() -> dict[str, Any]:
    with closing(_connect()) as conn:
        return {"ok": True, "server": SERVER_NAME, "release": RELEASE, **validate_database(conn)}


def _rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _row(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        result = conn.execute(sql, params).fetchone()
        return dict(result) if result else None


def _scalar(sql: str, params: tuple[Any, ...] = ()) -> Any:
    with closing(_connect()) as conn:
        return conn.execute(sql, params).fetchone()[0]


def _clip(text: str | None, chars: int | None = DEFAULT_TEXT_CHARS) -> str | None:
    if text is None:
        return None
    max_chars = max(500, min(int(chars or DEFAULT_TEXT_CHARS), 50000))
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n\n[...truncated...]"


def _like(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _fts_query(query: str) -> str:
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    if len(tokens) > MAX_QUERY_TERMS:
        raise ValueError("Use at most 32 search terms.")
    return " ".join(f'"{token}"*' if len(token) >= 3 else f'"{token}"' for token in tokens)


def _snippet(text: str | None, query: str | None, chars: int = 600) -> str | None:
    if not text:
        return None

    clean = " ".join(text.split())
    if not clean:
        return None

    if query:
        match = re.search(re.escape(query), clean, flags=re.IGNORECASE)
        if match:
            start = max(0, match.start() - chars // 3)
            end = min(len(clean), start + chars)
            prefix = "..." if start else ""
            suffix = "..." if end < len(clean) else ""
            return prefix + clean[start:end].strip() + suffix

    return _short(clean, chars)


def _case_answer_table(row: dict[str, Any]) -> dict[str, str | None]:
    return {
        "dom": row["malnummer"],
        "relevans_i_caset": (
            "Formulera utifrån användarens faktiska omständigheter; ange kort "
            "varför domen bär eller inte bär slutsatsen."
        ),
        "princip_underlag": _clip(
            row.get("rattsfragor")
            or row.get("sammanfattning")
            or row.get("domslut")
            or row.get("lagrum")
            or row.get("titel"),
            900,
        ),
    }


def _text_status(row: dict[str, Any]) -> str:
    if row.get("fulltext"):
        return "fulltext"
    return "summary" if row.get("sammanfattning") else "metadata"


def _date_warning(row: dict[str, Any]) -> dict[str, str]:
    if row["malnummer"] == "AD 2026 nr 19":
        return {"date_warning": "Datum enligt originalet 2026-03-11. AD:s webbsida angav 2025-03-11."}
    date = row.get("datum") or ""
    if (date[:4] in {"2011", "2012", "2013", "2014"} and date.endswith("-01-01")) or row["malnummer"] == "AD 2019 nr 43":
        return {"date_warning": "Osäkert datum i arkivet. Kontrollera originalet."}
    return {}


def _case_summary(row: dict[str, Any], query: str | None = None) -> dict[str, Any]:
    # The complete metadata and answer_table remain available through get_ad_case.
    passage = row.get("passage") or row.get("sammanfattning") or row.get("titel")
    return {
        "malnummer": row["malnummer"],
        "datum": row["datum"],
        **_date_warning(row),
        "titel": _short(row.get("titel"), 140),
        "refererad": bool(row.get("refererad")),
        "anonymiserad": bool(row.get("anonymiserad")),
        "lagrum": row.get("lagrum"),
        "rattsfragor": row.get("rattsfragor"),
        "url": row.get("url"),
        "has_fulltext": bool(row.get("fulltext")),
        "text_status": _text_status(row),
        "snippet": _snippet(passage, query, 360),
    }


def _short(text: str | None, chars: int) -> str | None:
    if not text or len(text) <= chars:
        return text
    return text[:chars].rstrip() + "…"


def _citation(value: str) -> str | None:
    """Only treat an entire AD citation as a lookup. Never reinterpret SFS numbers."""
    value = _checked(value).casefold()
    match = re.fullmatch(r"ad\s*([0-9]{4})\s*(?:nr\.?|:)\s*([0-9]{1,4})", value)
    if match:
        year, number = map(int, match.groups())
    else:
        match = re.fullmatch(r"ad\s*(?:nr\.?\s*)?([0-9]{1,4})\s*/\s*([0-9]{2}|[0-9]{4})", value)
        if not match:
            return None
        number, year = map(int, match.groups())
        if len(match.group(2)) == 2:
            year += 1900 if year >= 90 else 2000
    return f"AD {year} nr {number}"


_EXTRA_CASE_FIELDS = ("document_type", "docket", "source_date", "source_pages",
                      "source_pdf_sha256", "redacted_emails")


def _case_by_malnummer(malnummer: str, with_text: bool) -> dict[str, Any] | None:
    # Custom archives may contain private columns. Only expose known public fields.
    citation = _citation(malnummer) or malnummer.strip()
    with closing(_connect()) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(domar)")}
        extra = "".join(f", {field}" for field in _EXTRA_CASE_FIELDS if field in columns)
        text = "fulltext" if with_text else "fulltext <> '' AS fulltext"
        row = conn.execute(f"""
            SELECT id, malnummer, datum, titel, url, sammanfattning, parter, lagrum,
                   rattsfragor, domslut, refererad, anonymiserad, source_name, source_ref,
                   {text}{extra}
            FROM domar WHERE malnummer = ? COLLATE NOCASE
        """, (citation,)).fetchone()
        return dict(row) if row is not None else None


def _law_reference(value: str) -> str:
    value = _checked(value)
    reference = LAW_ALIASES.get(value.casefold(), re.sub(r"^SFS\s+", "", value, flags=re.I))
    return re.sub(r"^(\d{4})\s*:\s*(\d+)$", r"\1:\2", reference)


def database_stats() -> dict[str, Any]:
    """Return high-level counts and date coverage for the AD database."""

    coverage = readiness()
    stats = _row(
        """
        SELECT
            COUNT(*) AS total_cases,
            MIN(datum) AS first_case_date,
            MAX(datum) AS latest_case_date,
            SUM(CASE WHEN fulltext IS NOT NULL AND fulltext != '' THEN 1 ELSE 0 END) AS cases_with_fulltext,
            SUM(CASE WHEN refererad = 1 THEN 1 ELSE 0 END) AS referenced_cases,
            SUM(CASE WHEN anonymiserad = 1 THEN 1 ELSE 0 END) AS anonymized_cases
        FROM domar
        """
    )
    return {
        **(stats or {}),
        "laws": _scalar("SELECT COUNT(*) FROM laws"),
        "forarbeten": _scalar("SELECT COUNT(*) FROM forarbeten"),
        "release": RELEASE,
        "notice": ARCHIVE_NOTICE,
        "case_index": coverage["case_index"],
        "data_version": coverage["latest_case_date"],
    }


# Project only the fields needed by search results. Avoid copying complete
# judgments into Python to render a 360-character preview.
_CASE_COLUMNS = """
    d.malnummer, d.datum, d.titel, d.refererad, d.anonymiserad,
    d.lagrum, d.rattsfragor, d.url, substr(d.sammanfattning, 1, 1200) AS sammanfattning,
    d.fulltext <> '' AS fulltext
"""
_CASE_PREVIEW = "substr(coalesce(nullif(d.sammanfattning,''), d.fulltext), 1, 1200) AS passage"


def search_ad_cases(
    query: str = "",
    year_from: int | None = None,
    year_to: int | None = None,
    refererad: bool | None = None,
    anonymiserad: bool | None = None,
    limit: int = 10,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Search historical AD cases. Continue with offset=next_result_offset on the last hit. An exact AD
    citation only returns that case. No hits does not mean no case exists.
    Use get_ad_case for evidence and database_stats for coverage.
    """
    if year_from is not None and year_to is not None and year_from > year_to:
        return []
    take = page_size(limit, offset) + 1
    query_text = _checked(query)
    citation = _citation(query_text)
    fts = None
    order = "d.datum DESC, CAST(substr(d.malnummer, 12) AS INTEGER) DESC, d.id"
    clauses: list[str] = []
    params: list[Any] = []
    if citation:
        clauses.append("d.malnummer = ?")
        params.append(citation)
    elif query_text:
        tokens = _fts_query(query_text)
        if not tokens:
            return []
        fts = tokens
        clauses.append("domar_fts MATCH ?")
        params.append(fts)

    if year_from is not None:
        clauses.append("d.datum >= ?")
        params.append(f"{year_from:04d}-01-01")
    if year_to is not None:
        clauses.append("d.datum <= ?")
        params.append(f"{year_to:04d}-12-31")
    for field, value in (("refererad", refererad), ("anonymiserad", anonymiserad)):
        if value is not None:
            clauses.append(f"d.{field} = ?")
            params.append(int(value))

    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    if fts:
        # Rank filtered IDs first. Computing snippets while sorting re-tokenizes
        # many long judgments that never make the page. CROSS JOIN keeps the
        # second MATCH outside the hits loop, avoiding one prefix scan per hit.
        rows = _rows(
            f"""
            WITH hits AS (
                SELECT d.id, bm25(domar_fts) AS score
                FROM domar_fts JOIN domar d ON d.id = domar_fts.rowid
                {where} ORDER BY score, {order} LIMIT ? OFFSET ?
            )
            SELECT {_CASE_COLUMNS},
                   coalesce(nullif(snippet(domar_fts, -1, '', '', '…', 36), ''),
                            substr(nullif(d.sammanfattning, ''), 1, 1200),
                            substr(d.fulltext, 1, 1200)) AS passage
            FROM domar_fts
            CROSS JOIN hits ON hits.id = domar_fts.rowid
            CROSS JOIN domar d ON d.id = hits.id
            WHERE domar_fts MATCH ?
            ORDER BY hits.score, {order}
            """,
            (*params, take, offset, fts),
        )
    else:
        rows = _rows(
            f"SELECT {_CASE_COLUMNS}, {_CASE_PREVIEW} FROM domar d {where} ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, take, offset),
        )
    return result_page((_case_summary(row, None if citation else query_text) for row in rows), limit, offset)


def get_ad_case(
    malnummer: str,
    include_fulltext: bool = False,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    offset: int = 0,
    section: str = "fulltext",
) -> dict[str, Any]:
    """Fetch AD 2025 nr 53, AD 2025:53 or AD 53/25.
    For 2026 decisions the same parameters return the original reasons and disposition headings.
    For the ruling set section='domslut', for reasons use 'domskäl'.
    For the whole document use include_fulltext=True and section='fulltext'.
    Repeat with next_offset as offset in the same section until has_more=False.
    Offsets are zero-based characters. Max 50,000 per call. Check errors and original source.
    """
    section = _checked(section)
    with_text = bool(include_fulltext or offset or section != "fulltext")
    row = _case_by_malnummer(malnummer, with_text)
    if row is None:
        return {"error": "Ingen sådan post i arkivet.", "notice": ARCHIVE_NOTICE}

    result = {
        key: value for key, value in row.items()
        if key not in {"fulltext", "refererad", "anonymiserad"}
        and not (value is None and key in _EXTRA_CASE_FIELDS)
    }
    result.update(
        refererad=bool(row.get("refererad")), anonymiserad=bool(row.get("anonymiserad")),
        has_fulltext=bool(row.get("fulltext")), text_status=_text_status(row),
        answer_table=_case_answer_table(row), notice=ARCHIVE_NOTICE, **_date_warning(row),
    )
    if row.get("redacted_emails"):
        result["text_note"] = "Externa e-postadresser är maskerade. Se originalet via source_ref."
    if with_text:
        result.update(read_case_text(row.get("fulltext"), section, offset, fulltext_chars))
    return fit_page(result)


def find_cases_by_law(
    law_reference: str, limit: int = 10, offset: int = 0
) -> list[dict[str, Any]]:
    """Match recorded lagrum by SFS or indexed statute name, e.g. LAS, DiskL or FLL.
    Also search free text. For more hits use offset=next_result_offset on the last hit.
    """
    reference = _law_reference(law_reference)
    if not reference or offset < 0:
        return []
    if re.fullmatch(r"\d{4}:\d+", reference):
        source = "domar_sfs s JOIN domar d ON d.id = s.case_id WHERE s.sfs = ?"
        value = reference
    else:
        source = "domar d WHERE d.lagrum LIKE ? ESCAPE '\\'"
        value = _like(reference)
    rows = _rows(
        f"""
        SELECT {_CASE_COLUMNS}, {_CASE_PREVIEW} FROM {source}
        ORDER BY d.datum DESC, CAST(substr(d.malnummer, 12) AS INTEGER) DESC, d.id
        LIMIT ? OFFSET ?
        """,
        (value, page_size(limit, offset) + 1, offset),
    )
    return result_page((_case_summary(row) for row in rows), limit, offset)


def search_law_text(query: str, limit: int = 10, offset: int = 0) -> list[dict[str, Any]]:
    """Search historical law texts and annotations. Verify current wording.
    Continue with offset=next_result_offset on the last hit.
    """
    take = page_size(limit, offset) + 1
    term = _law_reference(query)
    fields = "l.sfs, l.title, l.url, l.source_name, l.source_ref"
    if re.fullmatch(r"[0-9]{4}:[0-9]+", term):
        rows = _rows(f"SELECT {fields}, l.title AS passage FROM laws l WHERE l.sfs=? LIMIT ? OFFSET ?",
                     (term, take, offset))
    elif not term:
        rows = _rows(f"SELECT {fields}, substr(l.fulltext,1,1600) AS passage FROM laws l "
                     "ORDER BY l.sfs LIMIT ? OFFSET ?", (take, offset))
    else:
        tokens = _fts_query(term)
        if not tokens:
            return []
        rows = _rows(f"""
            SELECT {fields}, snippet(laws_fts, -1, '', '', '…', 45) AS passage
            FROM laws_fts JOIN laws l ON l.rowid = laws_fts.rowid
            WHERE laws_fts MATCH ? ORDER BY bm25(laws_fts), l.sfs LIMIT ? OFFSET ?
        """, (tokens, take, offset))
    for row in rows:
        row["snippet"] = _snippet(row.pop("passage") or row["title"], term)
    return result_page(rows, limit, offset)


def get_law(
    sfs: str,
    include_fulltext: bool = True,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    offset: int = 0,
) -> dict[str, Any]:
    """Get a historical law, e.g. LAS or 1982:80. Verify current wording.
    Continue with offset=next_offset until has_more is false.
    """
    key = _law_reference(sfs)
    with closing(_connect()) as conn:
        row = conn.execute("""
            SELECT l.sfs, l.title, l.url, l.source_name, l.source_ref, i.total_chars
            FROM laws l JOIN document_index i ON i.source='laws' AND i.identifier=l.sfs
            WHERE l.sfs=?
        """, (key,)).fetchone()
        if row is None:
            return {"error": "Lagtext saknas i arkivet."}
        result = dict(row)
        result["has_fulltext"] = bool(row["total_chars"])
        result["notice"] = "Historisk lagtext med kringmaterial. Kontrollera gällande lydelse hos Riksdagen."
        if include_fulltext or offset:
            result.update(document_page(conn, "laws", key, offset, fulltext_chars))
        return fit_page(result)


_WORK_COLUMNS = """
    f.doc_id, f.doc_type, f.title, f.url, f.source_name, f.source_ref, i.total_chars
"""
_WORK_INDEX = "JOIN document_index i ON i.source='forarbeten' AND i.identifier=f.doc_id"


def _work(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {
        **row, "has_fulltext": bool(row["total_chars"]),
        "resource_uri": "adfall://forarbete/" + quote(row["doc_id"], safe=""),
    }


def get_forarbete(
    doc_id: str, offset: int = 0, fulltext_chars: int = DEFAULT_TEXT_CHARS,
) -> dict[str, Any]:
    """Read one preparatory work by its doc_id, e.g. prop/1986/87:100.
    Continue with offset=next_offset while has_more. Offsets count Unicode characters.
    """
    key = _checked(doc_id)
    with closing(_connect()) as conn:
        row = conn.execute(
            f"SELECT {_WORK_COLUMNS} FROM forarbeten f {_WORK_INDEX} WHERE f.doc_id=?", (key,)
        ).fetchone()
        if row is None:
            return {"error": "Förarbetet saknas i arkivet."}
        page = document_page(conn, "forarbeten", key, offset, fulltext_chars)
        return fit_page({**_work(row), **page})


def get_forarbeten_for_law(
    sfs: str,
    include_fulltext: bool = False,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    limit: int = MAX_RESULTS,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """List preparatory works for an SFS number. For the next batch pass the last
    item's next_result_offset as offset. For more text from an individual item,
    call get_forarbete(doc_id, offset=next_offset). Both lists and texts are bounded.
    """
    take = page_size(limit, offset) + 1
    with closing(_connect()) as conn:
        rows = conn.execute(f"""
            SELECT {_WORK_COLUMNS}, lf.ref_label, lf.ref_url
            FROM law_forarbeten lf JOIN forarbeten f ON f.doc_id=lf.doc_id
            {_WORK_INDEX} WHERE lf.sfs=? ORDER BY f.doc_id LIMIT ? OFFSET ?
        """, (_law_reference(sfs), take, offset))

        def entries():
            for row in rows:
                item = _work(row)
                page = document_page(conn, "forarbeten", row["doc_id"], 0,
                                     fulltext_chars if include_fulltext else 1600)
                if include_fulltext:
                    item.update(page)
                else:
                    item["snippet"] = _snippet(page["fulltext"], row["title"])
                yield item

        return result_page(entries(), limit, offset)


def search_forarbeten(
    query: str, doc_type: str | None = None, limit: int = 10, offset: int = 0,
) -> list[dict[str, Any]]:
    """Search historical preparatory works. Continue with offset=next_result_offset
    from the last hit. Read the text with get_forarbete using the returned doc_id.
    """
    term = _checked(query)
    take = page_size(limit, offset) + 1
    params: list[Any] = []
    filters = []
    if term:
        tokens = _fts_query(term)
        if not tokens:
            return []
        filters.append("forarbeten_fts MATCH ?")
        params.append(tokens)
    if doc_type:
        filters.append("f.doc_type = ?")
        params.append(_checked(doc_type))
    where = "WHERE " + " AND ".join(filters) if filters else ""
    if term:
        # Rank before extracting matching snippets and never return whole texts.
        rows = _rows(f"""
            WITH hits AS (
                SELECT f.rowid AS id, bm25(forarbeten_fts) AS score
                FROM forarbeten_fts JOIN forarbeten f ON f.rowid = forarbeten_fts.rowid
                {where} ORDER BY score, f.doc_id LIMIT ? OFFSET ?
            )
            SELECT {_WORK_COLUMNS}, snippet(forarbeten_fts, -1, '', '', '…', 45) AS passage
            FROM forarbeten_fts
            CROSS JOIN hits ON hits.id = forarbeten_fts.rowid
            CROSS JOIN forarbeten f ON f.rowid = hits.id
            {_WORK_INDEX}
            WHERE forarbeten_fts MATCH ? ORDER BY hits.score, f.doc_id
        """, (*params, take, offset, tokens))
    else:
        rows = _rows(f"""
            SELECT {_WORK_COLUMNS}, f.title AS passage FROM forarbeten f
            {_WORK_INDEX} {where} ORDER BY f.doc_id LIMIT ? OFFSET ?
        """, (*params, take, offset))
    for row in rows:
        row["snippet"] = _snippet(row.pop("passage") or row["title"], term)
    return result_page((_work(row) for row in rows), limit, offset)


def case_resource(malnummer: str) -> dict[str, Any]:
    """Resource view of one AD case."""
    return get_ad_case(unquote(malnummer), include_fulltext=True)


def law_resource(sfs: str) -> dict[str, Any]:
    """Resource view of one imported law."""
    return get_law(unquote(sfs), include_fulltext=True)


def forarbete_resource(doc_id: str) -> dict[str, Any]:
    """First page of a preparatory work. Use the encoded resource_uri from search."""
    return get_forarbete(unquote(doc_id))
