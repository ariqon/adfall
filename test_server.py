"""Regression tests against the bundled snapshot and the real MCP ASGI application."""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

import mcp_server as server


class SearchTests(unittest.TestCase):
    def test_every_stored_citation_ranks_first_and_resolves(self):
        names = server._rows("SELECT malnummer FROM domar")
        self.assertEqual(len(names), 2671)
        for row in names:
            name = row["malnummer"]
            with self.subTest(name=name):
                self.assertEqual([x["malnummer"] for x in server.search_ad_cases(name)], [name])
                self.assertEqual(server.get_ad_case(name)["malnummer"], name)

    def test_alternate_citations(self):
        for citation in ["AD 2025:53", "ad 53/25", "AD 53/2025", "AD 2025 NR. 53", " ad 2025 nr 053 "]:
            self.assertEqual(server.search_ad_cases(citation)[0]["malnummer"], "AD 2025 nr 53")
            self.assertEqual(server.get_ad_case(citation)["malnummer"], "AD 2025 nr 53")
        self.assertEqual(server._citation("AD 131/93"), "AD 1993 nr 131")
        self.assertIsNone(server._citation("1982:80"))

    def test_reference_filters_and_no_false_matches(self):
        name = "AD 2025 nr 53"
        for filters in [{"year_from": 2026}, {"year_to": 2024}, {"refererad": False}, {"anonymiserad": True}]:
            self.assertEqual(server.search_ad_cases(name, **filters), [])
        self.assertEqual(len(server.search_ad_cases(name, 2025, 2025, True, False)), 1)
        self.assertEqual(server.search_ad_cases("AD 2025 nr 9999"), [])
        self.assertIn("notice", server.get_ad_case("AD 2025 nr 9999"))

    def test_fts_filters_and_compact_output(self):
        hits = server.search_ad_cases("uppsägning", 2018, 2025, True)
        self.assertEqual(len(hits), 10)
        for hit in hits:
            self.assertTrue("2018" <= hit["datum"][:4] <= "2025")
            self.assertTrue(hit["refererad"])
            self.assertNotIn("pdf_path", hit)
            self.assertNotIn("fulltext", hit)
            self.assertLessEqual(len(hit["snippet"]), 366)
        self.assertIn("uppsägning", hits[0]["snippet"].lower())

    def test_limits_and_order(self):
        hits = server.search_ad_cases(limit=100)
        self.assertEqual(len(hits), 50)
        self.assertEqual(server.search_ad_cases(limit=0), hits[:1])
        self.assertEqual([h["datum"] for h in hits], sorted([h["datum"] for h in hits], reverse=True))
        self.assertEqual(server.search_ad_cases("!?"), [])

    def test_metadata_and_date_warnings(self):
        self.assertEqual(server.get_ad_case("AD 2025:1")["text_status"], "metadata")
        self.assertEqual(server.get_ad_case("AD 1993:131")["text_status"], "summary")
        self.assertIn("date_warning", server.get_ad_case("AD 2011:2"))
        self.assertIn("date_warning", server.search_ad_cases("AD 2019:43")[0])
        self.assertNotIn("date_warning", server.get_ad_case("AD 2025:53"))

    def test_law_aliases_and_page_two(self):
        for alias, sfs in [("las", "1982:80"), ("MBL", "1976:580"), ("ATL", "1982:673")]:
            self.assertEqual(server.find_cases_by_law(alias), server.find_cases_by_law(sfs))
            self.assertEqual(server.get_law(alias, False)["sfs"], sfs)
        hits = server.find_cases_by_law("LAS", 50) + server.find_cases_by_law("SFS 1982:80", 50, 50)
        ids = {h["malnummer"] for h in hits}
        explicit = {r["malnummer"] for r in server._rows(
            "SELECT malnummer FROM domar WHERE lagrum LIKE '%1982:80%'"
        )}
        self.assertEqual(len(explicit), 64)
        self.assertTrue(explicit.issubset(ids))
        self.assertEqual(len(hits), len(ids))
        self.assertTrue(any("anställningsskyddslagen" in h["lagrum"].lower()
                            and "1982:80" not in h["lagrum"] for h in hits))
        self.assertEqual(server.find_cases_by_law(""), [])
        late = next(h for h in hits if h["malnummer"] == "AD 2018 nr 30")
        self.assertEqual(late["lagrum"], server.get_ad_case("AD 2018 nr 30")["lagrum"])

    def test_law_late_page(self):
        page = server.get_law("LAS", offset=106000, fulltext_chars=800)
        self.assertIn("sakliga skäl", page["fulltext"])
        self.assertEqual(page["next_offset"], 106800)
        self.assertIn("notice", page)
        self.assertEqual(server.search_law_text("LAS")[0]["sfs"], "1982:80")

    def test_document_lists_and_missing_text(self):
        self.assertEqual(len(server.get_forarbeten_for_law("LAS")), 32)
        self.assertTrue(server.search_forarbeten("anställningsskydd", doc_type="prop"))
        self.assertEqual(server.search_forarbeten("budget", doc_type="missing"), [])
        self.assertFalse(server.forarbete_resource("prop/2016/17:1")["has_fulltext"])

    def test_case_pagination_and_resources(self):
        text = server._scalar("SELECT fulltext FROM domar WHERE malnummer='AD 2024 nr 103'")
        first = server.case_resource("AD%202024%20nr%20103")
        self.assertEqual(first["fulltext"], text[:6000])
        self.assertEqual(first["next_offset"], 6000)
        self.assertEqual(server.get_ad_case("AD 2024:103", offset=68000)["fulltext"], text[68000:])
        self.assertIn("error", server.get_ad_case("AD 2025:1", True))
        self.assertIn("error", server.get_ad_case("AD 2024:103", offset=-1))
        self.assertEqual(server.law_resource("1982%3A80")["sfs"], "1982:80")

    def test_read_only_and_no_filesystem_paths(self):
        with closing(server._connect()) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("CREATE TABLE should_not_write (v INTEGER)")
        self.assertNotIn("database_path", server.database_stats())
        self.assertNotIn("pdf_path", server.get_ad_case("AD 2024:103"))


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {"ADFALL_API_KEY": ""})
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        cls.client = TestClient(server.app, base_url="http://localhost:8000")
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

    def test_initialize_and_schema(self):
        intro = self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                        "clientInfo": {"name": "tests", "version": "1"}})
        self.assertIn("2026-12-04", intro["instructions"])
        schema = {t["name"]: t["inputSchema"] for t in self.rpc("tools/list", {})["tools"]}
        self.assertEqual(len(schema), 8)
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
