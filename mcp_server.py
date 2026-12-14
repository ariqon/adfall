#!/usr/bin/env python3
"""Thin MCP transport adapter. Construct one session manager per application."""

from __future__ import annotations

import hmac
import logging
import os
import sqlite3
import sys

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

import adfall_queries as queries
from adfall_queries import ARCHIVE_NOTICE, RELEASE, SERVER_NAME
from runtime_support import RequestLogMiddleware, async_tool
from server_config import http_path as _mcp_path, server_port, transport_name

ANSWER_INSTRUCTIONS = ARCHIVE_NOTICE + """
Kontrollera database_stats för ansluten databas. Skilj partsuppgifter från AD:s
bedömning. Kontrollera domslut och domskäl före slutsatser. Följ next_offset
tills has_more är false vid behov. Om sista träffen har next_result_offset,
använd det värdet som offset för nästa resultatsida. För längre förarbeten,
använd get_forarbete med doc_id och next_offset.
Använd aldrig en avklippt sida som hela domen.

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


def _csv_env(name: str, default: list[str]) -> list[str]:
    value = os.environ.get(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _api_key() -> str | None:
    return os.environ.get("ADFALL_API_KEY", "").strip() or None


def _missing_railway_key() -> bool:
    return "RAILWAY_ENVIRONMENT_ID" in os.environ and not _api_key()


class ApiKeyMiddleware:
    """Small Bearer/X-API-Key guard for private remote deployments."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") == "/health":
            await self.app(scope, receive, send)
            return

        # A misconfigured release must fail Railway's readiness check too.
        if _missing_railway_key():
            response = JSONResponse({"ok": False}, status_code=503)
            await response(scope, receive, send)
            return

        expected = _api_key()
        if not expected or scope.get("path") == "/ready":
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin1").lower(): value.decode("latin1")
            for key, value in scope.get("headers", [])
        }
        authorization = headers.get("authorization", "")
        scheme, _, value = authorization.partition(" ")
        provided = value.strip() if scheme.lower() == "bearer" else headers.get("x-api-key", "")

        if not hmac.compare_digest(provided.encode(), expected.encode()):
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


def ready(_request: Request) -> JSONResponse:
    try:
        # Starlette's synchronous endpoint pool keeps probes independent of
        # the bounded workers used by the search tools.
        return JSONResponse(queries.readiness())
    except (OSError, sqlite3.Error, ValueError):
        return JSONResponse({"ok": False, "server": SERVER_NAME, "release": RELEASE}, status_code=503)


def adfall_answer_guidance() -> str:
    """Svarskonvention för juridiska svar som bygger på AD-domar."""

    return ANSWER_INSTRUCTIONS


def answer_guidance_resource() -> str:
    """Answer-format guidance for clients using AD cases."""

    return ANSWER_INSTRUCTIONS


def create_mcp() -> FastMCP:
    server = FastMCP(
        SERVER_NAME,
        instructions=ANSWER_INSTRUCTIONS,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=server_port(),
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

    def request_scope():
        try:
            request = server.get_context().request_context.request
        except ValueError:  # SDK calls outside an active transport request
            return None
        return getattr(request, "scope", None)

    annotations = ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
    )
    for func in (
        queries.database_stats, queries.search_ad_cases, queries.get_ad_case,
        queries.find_cases_by_law, queries.search_law_text, queries.get_law,
        queries.get_forarbeten_for_law, queries.search_forarbeten, queries.get_forarbete,
    ):
        server.tool(annotations=annotations)(async_tool(func, request_scope=request_scope))
    for template, func in (
        ("adfall://case/{malnummer}", queries.case_resource),
        ("adfall://law/{sfs}", queries.law_resource),
        ("adfall://forarbete/{doc_id}", queries.forarbete_resource),
    ):
        server.resource(template)(async_tool(func, request_scope=request_scope))
    server.resource("adfall://answer-guidance")(answer_guidance_resource)
    server.prompt()(adfall_answer_guidance)
    return server


def create_app(*, sse: bool = False) -> ASGIApp:
    server = create_mcp()
    app = server.sse_app() if sse else server.streamable_http_app()
    app.add_route("/health", health, methods=["GET"])
    app.add_route("/ready", ready, methods=["GET"])
    return RequestLogMiddleware(ApiKeyMiddleware(PublicEndpointNoiseMiddleware(app)))


def main() -> None:
    try:
        transport = transport_name()
        server_port()
        _mcp_path()
        queries.readiness()
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise SystemExit(
            f"Adfall configuration or database error: {exc}. Check ADFALL_DB_PATH "
            "and prepare_database.py before starting."
        ) from exc

    level = os.environ.get("ADFALL_MCP_LOG_LEVEL", "WARNING").upper()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    logging.getLogger("mcp").setLevel(getattr(logging, level, logging.WARNING))
    logging.getLogger("adfall.runtime").setLevel(logging.INFO)
    if transport in {"streamable-http", "sse"}:
        import uvicorn

        if _missing_railway_key():
            raise SystemExit("ADFALL_API_KEY is required for HTTP on Railway.")
        if not _api_key():
            print("WARNING: ADFALL_API_KEY is not set; remote MCP endpoint is public.", file=sys.stderr)
        uvicorn.run(
            create_app(sse=transport == "sse"),
            host=os.environ.get("HOST", "127.0.0.1" if transport == "sse" else "0.0.0.0"),
            port=server_port(),
            log_level=os.environ.get("LOG_LEVEL", "info").lower(),
            access_log=False,
        )
        return

    create_mcp().run(transport="stdio")


if __name__ == "__main__":
    main()
