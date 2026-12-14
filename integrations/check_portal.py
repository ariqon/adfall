"""Public smoke test, no personal data, secrets, registration or completed login."""

import argparse
import json
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = "https://mcp.humainacademy.se"
SERVER = ORIGIN + "/adfall/mcp"
META = ORIGIN + "/.well-known/oauth-protected-resource/adfall/mcp"
ISSUER = ORIGIN + "/api/auth"
HERE = Path(__file__).parent


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url, status=200, *, method="GET", token=None):
    assert url.startswith(ORIGIN + "/")
    headers = {"User-Agent": "humAIn-portal-test/1.0"}
    body = None
    if method == "POST":
        body = b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
        headers.update({"Accept": "application/json, text/event-stream", "Content-Type": "application/json"})
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        response = build_opener(Direct()).open(Request(url, body, headers, method=method), timeout=12)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (url, method, response.status)
        return response.headers, response.read(500000).decode("utf-8")


def local():
    directory = HERE / "chatgpt/humain-arbetsratt"
    mcp = json.loads((directory / "mcp.json").read_text())["mcpServers"]["adfall"]
    app = json.loads((directory / "plugin.json").read_text())
    claude = json.loads((HERE / "claude/.claude-plugin/plugin.json").read_text())
    assert claude["mcpServers"]["adfall"]["url"] == mcp["url"] == SERVER
    assert mcp["type"] == "streamable-http" and "headers" not in mcp
    auth = mcp["extensions"]["com.openai"]["auth"]
    assert auth["type"] == "oauth" and auth["client"] == {"mode": "cimd"}
    assert auth["authorizationUrl"] == ISSUER + "/oauth2/authorize"
    assert auth["tokenUrl"] == ISSUER + "/oauth2/token"
    assert "adfall" in auth["baseScopes"] and "afs" not in str(auth)
    extension = app["extensions"]["com.openai"]
    cases = extension["review"]["test_cases"]
    assert len(cases["positive"]) == 5 and len(cases["negative"]) == 3
    assert extension["publication"]["countries"] == []
    assert extension["review"]["commerce"] is False
    interface = extension["interface"]
    assert len(interface["shortDescription"]) <= 30
    for icon, size in (("logo", 256), ("composerIcon", 48)):
        data = (directory / interface[icon]).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(data[16:20], "big") >= size and data[16:20] == data[20:24]
    print("Both manifests, OAuth configuration, review cases and icons OK")
    return interface


def online(interface, wait):
    end = time.monotonic() + wait
    while True:
        try:
            meta = json.loads(get(META)[1])
            break
        except (AssertionError, OSError, ValueError):
            if time.monotonic() >= end:
                raise
            time.sleep(15)
    assert meta["resource"] == SERVER and meta["authorization_servers"] == [ISSUER]
    assert meta["scopes_supported"] == ["adfall"]
    issuer = json.loads(get(ORIGIN + "/.well-known/oauth-authorization-server/api/auth")[1])
    assert issuer["issuer"] == ISSUER and "S256" in issuer["code_challenge_methods_supported"]
    assert issuer["client_id_metadata_document_supported"] is True
    assert "none" in issuer["token_endpoint_auth_methods_supported"]
    assert "adfall" in issuer["scopes_supported"] and "afs" in issuer["scopes_supported"]
    for method, token in [("GET", None), ("POST", None), ("POST", "invalid-test-value")]:
        headers, body = get(SERVER, 401, method=method, token=token)
        assert META in headers["www-authenticate"] and "search_ad_cases" not in body
    for url, expected in [
        (interface["websiteURL"], ["Humain Academy AB"]),
        (interface["privacyPolicyURL"], ["Adfall", "Amsterdam (EU)", "Railway lagrar driftloggar i USA"]),
        (interface["termsOfServiceURL"], ["Arbetsrätt"]),
        (interface["supportURL"], ["mailto:"]),
        (ORIGIN + "/adfall/konto", ["Skapa konto och skicka länk", "Amsterdam (EU)"]),
        (ORIGIN + "/adfall/dokumentation", ["Amsterdam (EU)", "Railway lagrar tekniska loggar"]),
        (ORIGIN + "/adfall/dokumentation/en", ["Amsterdam (EU)", "Railway stores technical logs"]),
    ]:
        page = get(url)[1]
        for text in expected:
            assert text in page, (url, text)
    print("Portal pages, EU archive, PKCE, CIMD, account registration and invalid/absent tokens OK.")
    print("Test personal sign-in and authenticated tool calls separately.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--wait", type=int, default=0)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")
    info = local()
    if args.online:
        online(info, args.wait)
