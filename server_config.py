"""Validate deployment settings without initializing a transport."""

import os


def server_port() -> int:
    port = os.environ.get("PORT", "8000").strip()
    if not (port.isascii() and port.isdecimal() and len(port) <= 5 and 1 <= int(port) <= 65535):
        raise ValueError("PORT must be an integer from 1 to 65535")
    return int(port)


def http_path() -> str:
    value = os.environ.get("ADFALL_MCP_PATH", "/mcp").strip() or "/mcp"
    path = "/" + value.lstrip("/")
    if (path.rstrip("/") in {"", "/ready", "/health", "/robots.txt"}
            or any(c in path for c in "?#{}") or any(c.isspace() for c in path)):
        raise ValueError("Invalid or reserved ADFALL_MCP_PATH")
    return path


def transport_name() -> str:
    value = os.environ.get("ADFALL_TRANSPORT", "stdio").strip().lower()
    if value not in {"stdio", "streamable-http", "sse"}:
        raise ValueError("ADFALL_TRANSPORT must be stdio, streamable-http or sse")
    return value
