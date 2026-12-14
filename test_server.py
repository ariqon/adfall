"""Regression tests against the bundled snapshot and the real MCP ASGI application."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

import mcp_server as server


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {"ADFALL_API_KEY": ""})
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        cls.client = TestClient(server.create_app(), base_url="http://localhost:8000")
        cls.client.__enter__()
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    def post(self, method, params, headers=None):
        return self.client.post(server._mcp_path(), headers={
            "accept": "application/json, text/event-stream", **(headers or {})
        }, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})

    def rpc(self, method, params):
        response = self.post(method, params)
        self.assertEqual(response.status_code, 200)
        data = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
        result = json.loads(data)["result"]
        self.assertFalse(result.get("isError"), result.get("content", [])[:1])
        return result

    def call(self, name, **args):
        return self.rpc("tools/call", {"name": name, "arguments": args})["structuredContent"]

    def test_live_and_ready(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        ready = self.client.get("/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["release"], server.RELEASE)
        self.assertEqual(ready.json()["latest_case_date"], "2026-12-04")

    def test_unavailable_database(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.db"
            with patch.dict(os.environ, {"ADFALL_DB_PATH": str(path)}):
                for payload in [None, b"", b"corrupt"]:
                    if payload is not None:
                        path.write_bytes(payload)
                    response = self.client.get("/ready")
                    self.assertEqual(response.status_code, 503)
                    self.assertNotIn(str(path), response.text)
                    self.assertEqual(self.client.get("/health").status_code, 200)

    def test_hosts(self):
        for host in ["localhost:8000", "127.0.0.1:8000", "adfall-mcp-production.up.railway.app"]:
            self.assertEqual(self.post("tools/list", {}, {"host": host}).status_code, 200)
        self.assertEqual(self.post("tools/list", {}, {"host": "example.invalid"}).status_code, 421)

    def test_auth_and_probes(self):
        with patch.dict(os.environ, {"ADFALL_API_KEY": "test-key"}):
            self.assertEqual(self.client.get("/ready").status_code, 200)
            self.assertEqual(self.post("tools/list", {}).status_code, 401)
            for headers in [{"authorization": "Bearer test-key"}, {"x-api-key": "test-key"}]:
                self.assertEqual(self.post("tools/list", {}, headers).status_code, 200)

    def test_railway_requires_key_even_if_env_is_empty(self):
        for key in (None, "", "   "):
            with self.subTest(key=key), patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_ID": "test"}):
                if key is None:
                    os.environ.pop("ADFALL_API_KEY", None)
                else:
                    os.environ["ADFALL_API_KEY"] = key
                self.assertEqual(self.client.get("/health").status_code, 200)
                self.assertEqual(self.client.get("/ready").status_code, 503)
                self.assertEqual(self.client.get(server._mcp_path()).status_code, 503)
                self.assertEqual(self.post("tools/list", {}).status_code, 503)
                with patch.dict(os.environ, {"ADFALL_TRANSPORT": "streamable-http"}):
                    with self.assertRaisesRegex(SystemExit, "ADFALL_API_KEY"):
                        server.main()

    def test_railway_accepts_portal_and_denies_anonymous_calls(self):
        with patch.dict(os.environ, {"RAILWAY_ENVIRONMENT_ID": "test", "ADFALL_API_KEY": "test-key"}):
            self.assertEqual(self.client.get("/ready").status_code, 200)
            self.assertEqual(self.client.get(server._mcp_path()).status_code, 401)
            params = {"name": "database_stats", "arguments": {}}
            for h in [{}, {"x-api-key": "invalid"}, {"authorization": "test-key"},
                      {"authorization": "Bearer invalid"}]:
                self.assertEqual(self.post("tools/call", params, h).status_code, 401)
            for h in [{"x-api-key": "test-key"}, {"authorization": "Bearer test-key"}]:
                r = self.post("tools/call", params, h)
                self.assertEqual(r.status_code, 200)
                self.assertIn(server.RELEASE, r.text)

    def test_initialize_and_schema(self):
        intro = self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                        "clientInfo": {"name": "tests", "version": "1"}})
        self.assertIn("2026-12-04", intro["instructions"])
        schema = {t["name"]: t["inputSchema"] for t in self.rpc("tools/list", {})["tools"]}
        self.assertEqual(len(schema), 9)
        self.assertIn("get_forarbete", schema)
        self.assertTrue(all(tool["annotations"]["readOnlyHint"]
                            for tool in self.rpc("tools/list", {})["tools"]))
        self.assertIn("section", schema["get_ad_case"]["properties"])
        self.assertIn("offset", schema["get_ad_case"]["properties"])

    def test_citation_and_ruling(self):
        hits = self.call("search_ad_cases", query="AD 2025 nr 53")["result"]
        self.assertEqual([h["malnummer"] for h in hits], ["AD 2025 nr 53"])
        ruling = self.call("get_ad_case", malnummer="AD 2024:103", section="domslut")
        self.assertEqual(ruling["section_start"], 68408)
        self.assertTrue(ruling["fulltext"].startswith("Domslut"))

    def test_http_continuation(self):
        p = self.call("get_ad_case", malnummer="AD 2024:11", include_fulltext=True, fulltext_chars=50000)
        q = self.call("get_ad_case", malnummer="AD 2024:11", offset=p["next_offset"], fulltext_chars=50000)
        self.assertEqual(len(p["fulltext"] + q["fulltext"]), p["total_chars"])
        self.assertIn("Domslut", q["fulltext"])
        self.assertFalse(q["has_more"])

    def test_other_tools(self):
        self.assertEqual(self.call("database_stats")["release"], server.RELEASE)
        self.assertTrue(self.call("find_cases_by_law", law_reference="LAS")["result"])
        self.assertTrue(self.call("search_law_text", query="MBL")["result"])
        self.assertEqual(self.call("get_law", sfs="LAS", include_fulltext=False)["sfs"], "1982:80")
        self.assertTrue(self.call("get_forarbeten_for_law", sfs="LAS", limit=1)["result"])
        self.assertTrue(self.call("search_forarbeten", query="anställningsskydd", limit=1)["result"])

    def test_complete_wire_sizes_and_continuation(self):
        for size in (6000, 50000):
            offset = 0
            seen = set()
            while True:
                response = self.post("tools/call", {
                    "name": "get_forarbeten_for_law",
                    "arguments": {"sfs": "1974:371", "include_fulltext": True,
                                  "fulltext_chars": size, "offset": offset},
                })
                self.assertTrue(response.headers.get("x-request-id"))
                self.assertLessEqual(len(response.content), 128 * 1024)
                frame = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
                batch = json.loads(frame)["result"]["structuredContent"]["result"]
                for item in batch:
                    self.assertNotIn(item["doc_id"], seen)
                    seen.add(item["doc_id"])
                if "next_result_offset" not in batch[-1]:
                    break
                offset = batch[-1]["next_result_offset"]
                self.assertEqual(offset, len(seen))
            self.assertEqual(len(seen), 42)

    def test_encoded_resources_and_document_continuation(self):
        count = 0
        while True:
            batch = self.call("search_forarbeten", query="", limit=50, offset=count)["result"]
            for hit in batch:
                read = self.rpc("resources/read", {"uri": hit["resource_uri"]})
                first = json.loads(read["contents"][0]["text"])
                self.assertEqual(first["doc_id"], hit["doc_id"])
                self.assertEqual(first["has_fulltext"], hit["has_fulltext"])
                count += 1
            if "next_result_offset" not in batch[-1]:
                break
            self.assertEqual(batch[-1]["next_result_offset"], count)
        self.assertEqual(count, 150)
        page = self.call("get_forarbete", doc_id="prop/1986/87:100", offset=27_781_820)
        self.assertEqual(len(page["fulltext"]), 1)
        self.assertFalse(page["has_more"])

    def test_fresh_manager_for_each_lifespan(self):
        for _ in range(2):
            with TestClient(server.create_app(), base_url="http://localhost:8000") as client:
                self.assertEqual(client.get("/ready").status_code, 200)

    def test_sse_requires_same_api_key_as_http(self):
        with patch.dict(os.environ, {"ADFALL_API_KEY": "test-key"}):
            with TestClient(server.create_app(sse=True), base_url="http://localhost:8000") as client:
                self.assertEqual(client.get("/sse").status_code, 401)
                self.assertEqual(client.post("/messages/").status_code, 401)
