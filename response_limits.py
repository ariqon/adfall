"""Lossless page limits for both the structured result and its text representation."""

import json
from collections.abc import Iterable
from typing import Any

MAX_RESPONSE_BYTES = 128 * 1024
# Reserve room for the result envelope and continuation fields. Request IDs,
# HTTP headers and transport framing are outside the tool's control.
_BUDGET = MAX_RESPONSE_BYTES - 2048
MAX_RESULTS = 50
MAX_OFFSET = 2**63 - 1


def _cost(item: dict[str, Any]) -> int:
    # FastMCP 1.27 emits a JSON object *and* a pretty-printed text block for
    # every item. JSON quotes and line breaks in that block are escaped again.
    pretty = json.dumps(item, ensure_ascii=False, indent=2)
    return len(json.dumps(item, ensure_ascii=False).encode()) + len(
        json.dumps({"type": "text", "text": pretty}, ensure_ascii=False).encode()
    ) + 4


def fit_page(item: dict[str, Any]) -> dict[str, Any]:
    """Shorten only the requested text. Never cut a citation or silently lose text."""
    if _cost(item) <= _BUDGET:
        return item
    text = item.get("fulltext")
    if not text or "offset" not in item:
        raise ValueError("Metadata exceeds the response limit.")
    # Halve until both copies fit, preserving character positions even for
    # escaped control characters, emoji and combining characters.
    while len(text) > 1:
        text = text[:len(text) // 2]
        item = {**item, "fulltext": text, "has_more": True, "next_offset": item["offset"] + len(text)}
        if _cost(item) <= _BUDGET:
            return item
    raise ValueError("Metadata exceeds the response limit.")


def page_size(limit: int, offset: int) -> int:
    if not 0 <= offset <= MAX_OFFSET:
        raise ValueError("Invalid result offset.")
    return max(1, min(limit, MAX_RESULTS))


def result_page(items: Iterable[dict[str, Any]], limit: int, offset: int) -> list[dict[str, Any]]:
    """Consume at most one extra item. Continue with the actual number emitted."""
    limit = page_size(limit, offset)
    page = []
    remaining = _BUDGET
    for item in items:
        if len(page) == limit:
            break
        if not page:
            item = fit_page(item)
        cost = _cost(item)
        if cost > remaining:
            break
        page.append(item)
        remaining -= cost
    else:
        return page
    page[-1] = {**page[-1], "next_result_offset": offset + len(page)}
    return page
