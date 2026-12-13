#!/usr/bin/env python3
"""MCP server for the local Arbetsdomstolen database.

The server exposes narrow, read-only tools over ``arbetsdomstolen.db``.  The
query helpers are intentionally plain sqlite3 so they can be tested without an
MCP runtime installed; running the server itself requires the official
``mcp[cli]`` Python package.
"""

from __future__ import annotations

from contextlib import closing
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from case_text import read_case_text

try:
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError:  # pragma: no cover - exercised only when dependency is missing
    FastMCP = None  # type: ignore[assignment]
    TransportSecuritySettings = None  # type: ignore[assignment]

try:
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, PlainTextResponse
    from starlette.types import ASGIApp, Receive, Scope, Send
except ImportError:  # pragma: no cover - provided by the MCP runtime dependency
    Starlette = None  # type: ignore[assignment]
    Request = None  # type: ignore[assignment]
    JSONResponse = None  # type: ignore[assignment]
    PlainTextResponse = None  # type: ignore[assignment]
    ASGIApp = Any  # type: ignore[misc,assignment]
    Receive = Any  # type: ignore[misc,assignment]
    Scope = Any  # type: ignore[misc,assignment]
    Send = Any  # type: ignore[misc,assignment]


ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT / "arbetsdomstolen.db"
SERVER_NAME = "adfall"
RELEASE = "0.3.0"
ARCHIVE_NOTICE = (
    "Historiskt urval. Medföljande AD-arkiv till 2026-12-04. 41 av 77 poster för 2026 har fulltext. "
    "Kontrollera original, datum och gällande lagtext. Utebliven träff utesluter inte praxis."
)
LAW_ALIASES = {
    "las": "1982:80", "anställningsskyddslagen": "1982:80",
    "mbl": "1976:580", "medbestämmandelagen": "1976:580",
    "loa": "1994:260", "lra": "1974:371", "atl": "1982:673",
    "seml": "1977:480", "semesterlagen": "1977:480",
    "visselblåsarlagen": "2021:890", "aml": "1977:1160",
    "diskl": "2008:567", "fll": "1995:584",
}
MAX_LIMIT = 50
DEFAULT_TEXT_CHARS = 6000
DEFAULT_HTTP_PATH = "/mcp"
ANSWER_INSTRUCTIONS = ARCHIVE_NOTICE + """
Kontrollera database_stats för ansluten databas. Skilj partsuppgifter från AD:s
bedömning. Kontrollera domslut och domskäl före slutsatser. Följ next_offset
tills has_more är false vid behov. Använd aldrig en avklippt sida som hela domen.

Använd Adfall som en juridisk källdatabas, inte som ett färdigt juridiskt
ställningstagande. När AD-domar används som stöd i ett svar ska kopplingen
mellan domen och användarens faktiska omständigheter göras tydlig.
Avsluta svaret med en kompakt Markdown-tabell med rubriken
"Domar som bär slutsatsen" och dessa kolumner:

| Dom | Relevans i caset | Princip |

Ta bara med domar som faktiskt bär slutsatsen. I "Relevans i caset" ska du
kort ange hur domen mappar mot användarens fakta. I "Princip" ska du formulera
den rättsliga principen i en kärnfull mening. Om ingen AD-dom faktiskt bär
slutsatsen ska du säga det uttryckligen i stället för att lägga in en
dekorativ tabell.
"""


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _mcp_path() -> str:
    path = os.environ.get("ADFALL_MCP_PATH", DEFAULT_HTTP_PATH).strip() or DEFAULT_HTTP_PATH
    return path if path.startswith("/") else f"/{path}"


def _csv_env(name: str, default: list[str]) -> list[str]:
    value = os.environ.get(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


mcp = (
    FastMCP(
        SERVER_NAME,
        instructions=ANSWER_INSTRUCTIONS,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=_env_int("PORT", 8000),
        streamable_http_path=_mcp_path(),
        stateless_http=os.environ.get("ADFALL_STATELESS_HTTP", "true").lower()
        not in {"0", "false", "no"},
        transport_security=TransportSecuritySettings(
            allowed_hosts=_csv_env(
                "ADFALL_ALLOWED_HOSTS",
                [
                    "127.0.0.1",
                    "localhost",
                    "localhost:*",
                    "127.0.0.1:*",
                    "adfall-mcp-production.up.railway.app",
                ],
            ),
            allowed_origins=_csv_env(
                "ADFALL_ALLOWED_ORIGINS",
                [
                    "https://adfall-mcp-production.up.railway.app",
                ],
            ),
        ),
    )
    if FastMCP and TransportSecuritySettings
    else None
)


def _register_tool(func):
    return mcp.tool()(func) if mcp else func


def _register_resource(uri: str):
    def decorator(func):
        return mcp.resource(uri)(func) if mcp else func

    return decorator


def _register_prompt(func):
    return mcp.prompt()(func) if mcp else func


def _db_path() -> Path:
    return Path(os.environ.get("ADFALL_DB_PATH", DEFAULT_DB_PATH)).expanduser().resolve()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    if not path.exists():
        raise FileNotFoundError("Run python prepare_database.py or set ADFALL_DB_PATH.")

    uri = f"file:{quote(path.as_posix(), safe='/:')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _api_key() -> str | None:
    return os.environ.get("ADFALL_API_KEY")


class ApiKeyMiddleware:
    """Small Bearer/X-API-Key guard for private remote deployments."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in {"/health", "/ready"}:
            await self.app(scope, receive, send)
            return

        expected = _api_key()
        if not expected:
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin1").lower(): value.decode("latin1")
            for key, value in scope.get("headers", [])
        }
        authorization = headers.get("authorization", "")
        bearer = authorization.removeprefix("Bearer ").strip()
        provided = bearer or headers.get("x-api-key", "")

        if provided != expected:
            response = JSONResponse({"error": "Unauthorized"}, status_code=401)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


class PublicEndpointNoiseMiddleware:
    """Friendly responses for browser/crawler traffic on the public endpoint."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method")
        path = scope.get("path")

        if method == "GET" and path == "/robots.txt":
            response = PlainTextResponse("User-agent: *\nDisallow: /\n")
            await response(scope, receive, send)
            return

        if method == "GET" and path == _mcp_path():
            headers = {
                key.decode("latin1").lower(): value.decode("latin1")
                for key, value in scope.get("headers", [])
            }
            accept = headers.get("accept", "").lower()
            if "text/event-stream" not in accept:
                response = JSONResponse(
                    {
                        "ok": True,
                        "server": SERVER_NAME,
                        "transport": "streamable-http",
                        "endpoint": _mcp_path(),
                        "message": "Use an MCP client or POST JSON-RPC requests to this endpoint.",
                    }
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)


async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "server": SERVER_NAME})


def readiness() -> dict[str, Any]:
    """Exercise all search indexes and the columns used by the tools, read-only."""
    with closing(_connect()) as conn:
        for index, table, key, columns in (
            ("domar_fts", "domar", "id", "malnummer, datum, refererad, anonymiserad, lagrum, titel, "
             "sammanfattning, rattsfragor, domslut, url, fulltext"),
            ("laws_fts", "laws", "rowid", "sfs, title, source_name, source_ref, url, fulltext"),
            ("forarbeten_fts", "forarbeten", "rowid", "doc_id, doc_type, title, source_name, source_ref, url, fulltext"),
        ):
            conn.execute(f"SELECT {columns} FROM {table} LIMIT 0")
            # Pick a term from the local vocabulary rather than relying on one case.
            term = {"domar": "AD", "laws": "lag", "forarbeten": "prop"}[table]
            if not conn.execute(
                f"SELECT 1 FROM {index} JOIN {table} ON {table}.{key}={index}.rowid "
                f"WHERE {index} MATCH ? LIMIT 1", (term,)
            ).fetchone():
                raise ValueError("Search index unavailable")
        if not conn.execute("SELECT doc_id, sfs, ref_label, ref_url FROM law_forarbeten LIMIT 1").fetchone():
            raise ValueError("Missing linked documents")
        latest = conn.execute("SELECT max(datum) FROM domar").fetchone()[0]
        if not latest:
            raise ValueError("Missing coverage")
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name='domar_fts'").fetchone()[0]
    return {"ok": True, "server": SERVER_NAME, "release": RELEASE, "latest_case_date": latest,
            "case_index": "compact" if "detail=none" in ddl.replace(" ", "").lower() else "full"}


def ready(_request: Request) -> JSONResponse:
    try:
        return JSONResponse(readiness())
    except (OSError, sqlite3.Error, ValueError):
        return JSONResponse({"ok": False, "server": SERVER_NAME, "release": RELEASE}, status_code=503)


def create_app() -> Starlette:
    if mcp is None or Starlette is None:
        raise RuntimeError("Missing MCP/Starlette dependencies. Install `mcp[cli]`.")

    app = mcp.streamable_http_app()
    app.add_route("/health", health, methods=["GET"])
    app.add_route("/ready", ready, methods=["GET"])
    return ApiKeyMiddleware(PublicEndpointNoiseMiddleware(app))


app = create_app() if mcp and Starlette else None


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


def _limit(limit: int | None) -> int:
    if limit is None:
        return 10
    return max(1, min(int(limit), MAX_LIMIT))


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


def _table_exists(name: str) -> bool:
    return bool(
        _row(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type IN ('table', 'virtual table') AND name = ?
            """,
            (name,),
        )
    )


def _fts_query(query: str) -> str:
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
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
    passage = row.get("passage") or row.get("sammanfattning") or row.get("fulltext") or row.get("titel")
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
    value = value.strip().casefold()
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


def _case_by_malnummer(malnummer: str) -> dict[str, Any] | None:
    return _row("SELECT * FROM domar WHERE malnummer = ? COLLATE NOCASE", (_citation(malnummer) or malnummer.strip(),))


def _law_reference(value: str) -> str:
    value = value.strip()
    reference = LAW_ALIASES.get(value.casefold(), re.sub(r"^SFS\s+", "", value, flags=re.I))
    return re.sub(r"^(\d{4})\s*:\s*(\d+)$", r"\1:\2", reference)


@_register_tool
def database_stats() -> dict[str, Any]:
    """Return high-level counts and date coverage for the AD database."""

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
        "case_index": readiness()["case_index"],
    }


@_register_tool
def search_ad_cases(
    query: str = "",
    year_from: int | None = None,
    year_to: int | None = None,
    refererad: bool | None = None,
    anonymiserad: bool | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search the historical AD archive (bundled through 2026-12-04). An exact AD
    citation only returns that case. No hits does not mean no case exists.
    Use get_ad_case for evidence and database_stats for coverage.
    """
    if year_from is not None and year_to is not None and year_from > year_to:
        return []
    query_text = query.strip()
    citation = _citation(query_text)
    fts = None
    order = "d.datum DESC, CAST(substr(d.malnummer, 12) AS INTEGER) DESC"
    clauses: list[str] = []
    params: list[Any] = []
    if citation:
        clauses.append("d.malnummer = ?")
        params.append(citation)
    elif query_text:
        tokens = _fts_query(query_text)
        if not tokens:
            return []
        if _table_exists("domar_fts"):
            fts = tokens
            clauses.append("domar_fts MATCH ?")
            params.append(fts)
        else:
            columns = ("malnummer", "titel", "sammanfattning", "parter",
                       "lagrum", "rattsfragor", "domslut", "fulltext")
            clauses.append("(" + " OR ".join(
                f"d.{column} LIKE ? ESCAPE '\\'" for column in columns
            ) + ")")
            params.extend([_like(query_text)] * len(columns))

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
                {where} ORDER BY score, {order} LIMIT ?
            )
            SELECT d.malnummer, d.datum, d.titel, d.refererad, d.anonymiserad,
                   d.lagrum, d.rattsfragor, d.url, d.sammanfattning,
                   d.fulltext <> '' AS fulltext,
                   coalesce(nullif(snippet(domar_fts, -1, '', '', '…', 36), ''),
                            nullif(d.sammanfattning, ''), d.fulltext) AS passage
            FROM domar_fts
            CROSS JOIN hits ON hits.id = domar_fts.rowid
            CROSS JOIN domar d ON d.id = hits.id
            WHERE domar_fts MATCH ?
            ORDER BY hits.score, {order}
            """,
            (*params, _limit(limit), fts),
        )
    else:
        rows = _rows(
            f"SELECT d.* FROM domar d {where} ORDER BY {order} LIMIT ?",
            (*params, _limit(limit)),
        )
    return [_case_summary(row, None if citation else query_text) for row in rows]


@_register_tool
def get_ad_case(
    malnummer: str,
    include_fulltext: bool = False,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    offset: int = 0,
    section: str = "fulltext",
) -> dict[str, Any]:
    """Fetch AD 2025 nr 53, AD 2025:53 or AD 53/25. Historical archive through 2026-12-04.
    For 2026 decisions the same parameters return the original reasons and disposition headings.
    For the ruling set section='domslut', for reasons use 'domskäl'.
    For the whole document use include_fulltext=True and section='fulltext'.
    Repeat with next_offset as offset in the same section until has_more=False.
    Offsets are zero-based characters. Max 50,000 per call. Check errors and original source.
    """
    row = _case_by_malnummer(malnummer)
    if row is None:
        return {"error": "Ingen sådan post i arkivet.", "notice": ARCHIVE_NOTICE}

    result = {
        key: value for key, value in row.items()
        if key not in {"fulltext", "refererad", "anonymiserad", "pdf_path", "created_at"}
        and not (value is None and key in {"document_type", "docket", "source_date",
                                          "source_pages", "source_pdf_sha256", "redacted_emails"})
    }
    result.update(
        refererad=bool(row.get("refererad")), anonymiserad=bool(row.get("anonymiserad")),
        has_fulltext=bool(row.get("fulltext")), text_status=_text_status(row),
        answer_table=_case_answer_table(row), notice=ARCHIVE_NOTICE, **_date_warning(row),
    )
    if row.get("redacted_emails"):
        result["text_note"] = "Externa e-postadresser är maskerade. Se originalet via source_ref."
    if include_fulltext or offset or section != "fulltext":
        result.update(read_case_text(row.get("fulltext"), section, offset, fulltext_chars))
    return result


@_register_tool
def find_cases_by_law(
    law_reference: str, limit: int = 10, offset: int = 0
) -> list[dict[str, Any]]:
    """Match recorded lagrum by SFS or indexed statute name, e.g. LAS or 1982:80.
    Incomplete historical metadata.
    For mentions outside this field use search_ad_cases. Offset counts results.
    """
    reference = _law_reference(law_reference)
    if not reference or offset < 0:
        return []
    if re.fullmatch(r"\d{4}:\d+", reference) and _table_exists("domar_sfs"):
        rows = _rows(
            """
            SELECT d.* FROM domar_sfs s JOIN domar d ON d.id = s.case_id
            WHERE s.sfs = ?
            ORDER BY d.datum DESC, CAST(substr(d.malnummer, 12) AS INTEGER) DESC
            LIMIT ? OFFSET ?
            """,
            (reference, _limit(limit), offset),
        )
        return [_case_summary(row) for row in rows]
    rows = _rows(
        """
        SELECT * FROM domar
        WHERE lagrum LIKE ? ESCAPE '\\'
        ORDER BY datum DESC, CAST(substr(malnummer, 12) AS INTEGER) DESC
        LIMIT ? OFFSET ?
        """,
        (_like(reference), _limit(limit), offset),
    )
    return [_case_summary(row) for row in rows]


@_register_tool
def search_law_text(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Search historical law texts and annotations, not necessarily current law."""
    query_text = _law_reference(query)
    if re.fullmatch(r"[0-9]{4}:[0-9]+", query_text):
        law = _row("SELECT sfs, title, url, source_name, source_ref FROM laws WHERE sfs = ?", (query_text,))
        return [{**law, "snippet": law["title"]}] if law else []
    if query_text and _table_exists("laws_fts"):
        fts_query = _fts_query(query_text)
        if fts_query:
            rows = _rows(
                """
                SELECT l.sfs, l.title, l.url, l.source_name, l.source_ref, l.fulltext
                FROM laws_fts
                JOIN laws l ON l.rowid = laws_fts.rowid
                WHERE laws_fts MATCH ?
                ORDER BY bm25(laws_fts), l.sfs
                LIMIT ?
                """,
                (fts_query, _limit(limit)),
            )
            return [
                {
                    "sfs": row["sfs"],
                    "title": row["title"],
                    "url": row["url"],
                    "source_name": row["source_name"],
                    "source_ref": row["source_ref"],
                    "snippet": _snippet(row.get("fulltext") or row.get("title"), query_text),
                }
                for row in rows
            ]

    pattern = _like(query.strip())
    rows = _rows(
        """
        SELECT sfs, title, url, source_name, source_ref, fulltext
        FROM laws
        WHERE title LIKE ? ESCAPE '\\' OR COALESCE(fulltext, '') LIKE ? ESCAPE '\\'
        ORDER BY sfs
        LIMIT ?
        """,
        (pattern, pattern, _limit(limit)),
    )
    return [
        {
            "sfs": row["sfs"],
            "title": row["title"],
            "url": row["url"],
            "source_name": row["source_name"],
            "source_ref": row["source_ref"],
            "snippet": _snippet(row.get("fulltext") or row.get("title"), query.strip()),
        }
        for row in rows
    ]


@_register_tool
def get_law(
    sfs: str,
    include_fulltext: bool = True,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    offset: int = 0,
) -> dict[str, Any]:
    """Historical law snapshot with annotations, e.g. LAS or 1982:80. Verify current wording.
    Use next_offset for subsequent pages.
    """

    row = _row(
        """
        SELECT *
        FROM laws
        WHERE sfs = ?
        """,
        (_law_reference(sfs),),
    )
    if row is None:
        return {"error": f"No law found for {sfs!r}"}

    result = {key: value for key, value in row.items() if key != "fulltext"}
    result["has_fulltext"] = bool(row.get("fulltext"))
    result["notice"] = "Historisk lagtext med kringmaterial. Kontrollera gällande lydelse hos Riksdagen."
    if include_fulltext or offset:
        result.update(read_case_text(row.get("fulltext"), "fulltext", offset, fulltext_chars))
    return result


def _has_document(text: str | None) -> bool:
    return bool(text and "Dokumentttext saknas" not in text[:500])


@_register_tool
def get_forarbeten_for_law(
    sfs: str,
    include_fulltext: bool = False,
    fulltext_chars: int = DEFAULT_TEXT_CHARS,
    limit: int = MAX_LIMIT,
) -> list[dict[str, Any]]:
    """List preparatory works linked to a specific SFS number."""

    rows = _rows(
        """
        SELECT f.doc_id, f.doc_type, f.title, f.url, f.source_name, f.source_ref,
               substr(f.fulltext, 1, ?) AS fulltext, lf.ref_label, lf.ref_url
        FROM law_forarbeten lf
        JOIN forarbeten f ON f.doc_id = lf.doc_id
        WHERE lf.sfs = ?
        ORDER BY f.doc_id
        LIMIT ?
        """,
        (50001 if include_fulltext else 1600, _law_reference(sfs), _limit(limit)),
    )
    results = []
    for row in rows:
        item = {key: value for key, value in row.items() if key != "fulltext"}
        item["has_fulltext"] = _has_document(row.get("fulltext"))
        if include_fulltext:
            item["fulltext"] = _clip(row.get("fulltext"), fulltext_chars) if item["has_fulltext"] else None
        else:
            item["snippet"] = _snippet(row.get("fulltext"), row.get("title"))
        results.append(item)
    return results


@_register_tool
def search_forarbeten(
    query: str,
    doc_type: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search imported preparatory works by title and fulltext."""

    query_text = query.strip()
    if query_text and _table_exists("forarbeten_fts"):
        fts_query = _fts_query(query_text)
        if fts_query:
            clauses = ["forarbeten_fts MATCH ?"]
            params: list[Any] = [fts_query]

            if doc_type:
                clauses.append("f.doc_type = ?")
                params.append(doc_type.strip())

            sql = f"""
                WITH hits AS (
                    SELECT f.rowid AS id, bm25(forarbeten_fts) AS score
                    FROM forarbeten_fts
                    JOIN forarbeten f ON f.rowid = forarbeten_fts.rowid
                    WHERE {' AND '.join(clauses)}
                    ORDER BY score, f.doc_id LIMIT ?
                )
                SELECT f.doc_id, f.doc_type, f.title, f.url, f.source_name, f.source_ref,
                       snippet(forarbeten_fts, -1, '', '', '…', 45) AS passage,
                       substr(f.fulltext, 1, 500) AS fulltext
                FROM forarbeten_fts
                CROSS JOIN hits ON hits.id = forarbeten_fts.rowid
                CROSS JOIN forarbeten f ON f.rowid = hits.id
                WHERE forarbeten_fts MATCH ?
                ORDER BY hits.score, f.doc_id
            """
            rows = _rows(sql, (*params, _limit(limit), fts_query))
            return [
                {
                    "doc_id": row["doc_id"],
                    "doc_type": row["doc_type"],
                    "title": row["title"],
                    "url": row["url"],
                    "source_name": row["source_name"],
                    "source_ref": row["source_ref"],
                    "has_fulltext": _has_document(row.get("fulltext")),
                    "snippet": _snippet(row.get("passage") or row.get("fulltext") or row.get("title"), query_text),
                }
                for row in rows
            ]

    clauses = [
        "(title LIKE ? ESCAPE '\\' OR COALESCE(fulltext, '') LIKE ? ESCAPE '\\')"
    ]
    params: list[Any] = [_like(query.strip()), _like(query.strip())]

    if doc_type:
        clauses.append("doc_type = ?")
        params.append(doc_type.strip())

    sql = f"""
        SELECT doc_id, doc_type, title, url, source_name, source_ref, substr(fulltext, 1, 1600) AS fulltext
        FROM forarbeten
        WHERE {' AND '.join(clauses)}
        ORDER BY doc_id
        LIMIT ?
    """
    params.append(_limit(limit))
    rows = _rows(sql, tuple(params))
    return [
        {
            "doc_id": row["doc_id"],
            "doc_type": row["doc_type"],
            "title": row["title"],
            "url": row["url"],
            "source_name": row["source_name"],
            "source_ref": row["source_ref"],
            "has_fulltext": _has_document(row.get("fulltext")),
            "snippet": _snippet(row.get("fulltext") or row.get("title"), query.strip()),
        }
        for row in rows
    ]


@_register_prompt
def adfall_answer_guidance() -> str:
    """Svarskonvention for juridiska svar som bygger pa AD-domar."""

    return ANSWER_INSTRUCTIONS


@_register_resource("adfall://answer-guidance")
def answer_guidance_resource() -> str:
    """Answer-format guidance for clients using AD cases."""

    return ANSWER_INSTRUCTIONS


@_register_resource("adfall://case/{malnummer}")
def case_resource(malnummer: str) -> dict[str, Any]:
    """Resource view of one AD case."""

    return get_ad_case(unquote(malnummer), include_fulltext=True)


@_register_resource("adfall://law/{sfs}")
def law_resource(sfs: str) -> dict[str, Any]:
    """Resource view of one imported law."""

    return get_law(unquote(sfs), include_fulltext=True)


@_register_resource("adfall://forarbete/{doc_id}")
def forarbete_resource(doc_id: str) -> dict[str, Any]:
    """Resource view of one preparatory-work document."""

    doc_id = unquote(doc_id)
    row = _row("SELECT * FROM forarbeten WHERE doc_id = ?", (doc_id.strip(),))
    if row is None:
        return {"error": f"No forarbete found for {doc_id!r}"}
    result = {key: value for key, value in row.items() if key != "fulltext"}
    result["has_fulltext"] = _has_document(row.get("fulltext"))
    result["fulltext"] = _clip(row.get("fulltext"), DEFAULT_TEXT_CHARS) if result["has_fulltext"] else None
    return result


def main() -> None:
    if mcp is None:
        raise SystemExit(
            "Missing dependency: install with `uv add \"mcp[cli]\"` "
            "or `python3 -m pip install \"mcp[cli]\"`."
        )

    transport = os.environ.get("ADFALL_TRANSPORT", "stdio")
    if transport == "streamable-http":
        import logging
        import uvicorn

        mcp_log_level = os.environ.get("ADFALL_MCP_LOG_LEVEL", "WARNING").upper()
        logging.getLogger("mcp").setLevel(getattr(logging, mcp_log_level, logging.WARNING))

        if not _api_key():
            print(
                "WARNING: ADFALL_API_KEY is not set; remote MCP endpoint is public.",
                file=sys.stderr,
            )
        uvicorn.run(
            "mcp_server:app",
            host=os.environ.get("HOST", "0.0.0.0"),
            port=_env_int("PORT", 8000),
            log_level=os.environ.get("LOG_LEVEL", "info").lower(),
        )
        return

    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
