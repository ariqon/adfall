"""Small, read-only smoke test of the bundled release at an explicit HTTP URL."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import tomllib


def check(base, wait):
    release = tomllib.loads(Path(__file__).with_name("pyproject.toml").read_text())["project"]["version"]
    base = base.rstrip("/")
    deadline = time.monotonic() + wait
    while True:
        try:
            with urlopen(base + "/ready", timeout=5) as response:
                ready = json.load(response)
            if ready["ok"] and ready["release"] == release:
                break
        except (URLError, ConnectionError, TimeoutError):
            # Docker can bind the host port before Uvicorn starts listening.
            # Only readiness is retried. A failed MCP request must fail the test.
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Expected a healthy Adfall {release} at {base}")
        time.sleep(5 if wait > 30 else 1)

    ids = count(1)
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    # CI holds no archive secret. Production must reject direct access.
    if base == "https://adfall-mcp-production.up.railway.app":
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode()
        try:
            with urlopen(Request(base + "/mcp", payload, headers), timeout=10):
                raise RuntimeError("The production archive accepted an anonymous MCP request")
        except HTTPError as exc:
            with exc:
                if exc.code != 401 or json.load(exc).get("error") != "Unauthorized":
                    raise
        print(f"Adfall {release} ready, direct anonymous MCP access denied.")
        return

    def rpc(method, params, *, notify=False):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            body["id"] = next(ids)
        req = Request(base + "/mcp", json.dumps(body).encode(), headers)
        with urlopen(req, timeout=20) as response:
            if notify:
                assert response.status == 202
                return
            assert response.headers["X-Request-ID"]
            raw = response.read()
        if len(raw) > 128 * 1024:
            raise ValueError(f"{method} returned {len(raw)} bytes")
        frames = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith(b"data: ")]
        frame = next(f for f in frames if f.get("id") == body["id"])
        result = frame["result"]
        if result.get("isError"):
            raise RuntimeError(f"Tool failed: {params.get('name')}")
        return result

    intro = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                              "clientInfo": {"name": "adfall-release-check", "version": release}})
    assert intro["serverInfo"]["name"] == "adfall"
    headers["MCP-Protocol-Version"] = intro["protocolVersion"]
    rpc("notifications/initialized", {}, notify=True)
    tools = rpc("tools/list", {})["tools"]
    assert len(tools) == 9 and all(t["annotations"]["readOnlyHint"] for t in tools)

    def call(name, **args):
        data = rpc("tools/call", {"name": name, "arguments": args})["structuredContent"]
        return data.get("result", data)

    stats = call("database_stats")
    assert stats["release"] == release and stats["total_cases"] == 2671
    assert stats["latest_case_date"] == ready["latest_case_date"] == "2026-12-04"
    links = call("get_forarbeten_for_law", sfs="1974:371", include_fulltext=True, fulltext_chars=50000)
    assert links and links[-1]["next_result_offset"] == len(links)
    following = call("get_forarbeten_for_law", sfs="1974:371", offset=len(links), limit=1)
    assert following[0]["doc_id"] not in [r["doc_id"] for r in links]
    last = call("get_forarbete", doc_id="prop/1986/87:100", offset=27_781_820)
    assert len(last["fulltext"]) == 1 and not last["has_more"]
    assert call("get_ad_case", malnummer="AD 2026:77", section="domslut")["original_heading"] == "DOMSLUT"
    assert call("search_law_text", query="LAS")[0]["sfs"] == "1982:80"
    assert call("get_law", sfs="LAS", offset=106000)["offset"] == 106000
    for alias in ("DiskL", "FLL"):
        assert "AD 2020 nr 53" in {r["malnummer"] for r in call("find_cases_by_law", law_reference=alias, limit=50)}
    with ThreadPoolExecutor(max_workers=4) as pool:
        slow = pool.submit(call, "search_forarbeten", query="anställningsskydd")
        lookups = [pool.submit(call, "search_ad_cases", query=f"AD 2026:{n}") for n in range(1, 11)]
        for n, result in enumerate(lookups, 1):
            assert result.result()[0]["malnummer"] == f"AD 2026 nr {n}"
        assert slow.result()
    assert call("database_stats")["release"] == release
    print(f"Adfall {release} passed HTTP checks for 9 tools, paging and concurrent searches.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--wait", type=int, default=30, help="Seconds to wait for the expected version")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    check(args.base_url, args.wait)
