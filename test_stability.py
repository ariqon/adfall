"""Offline cross-module, payload and load tests. No transport is loaded."""

import asyncio
import inspect
import json
import os
import sqlite3
import threading
import unittest
from contextlib import closing
from unittest.mock import patch
from urllib.parse import urlsplit

import adfall_queries as queries
from response_limits import MAX_RESPONSE_BYTES, fit_page, result_page
from runtime_support import async_tool
from server_config import http_path, server_port, transport_name


def result_bytes(data):
    """Model the pinned SDK's dual result; measure UTF-8 bytes, not character count."""
    is_list = isinstance(data, list)
    items = data if is_list else [data]
    response = {
        "jsonrpc": "2.0", "id": 1,
        "result": {
            "content": [{"type": "text", "text": json.dumps(row, ensure_ascii=False, indent=2)}
                        for row in items],
            "structuredContent": {"result": data} if is_list else data,
            "isError": False,
        },
    }
    return len(json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode())


class ResultTests(unittest.TestCase):
    def test_budget_includes_escaped_text_and_structured_data(self):
        for unit in ('"\\\n', 'å😀', '\x00\x01', "a"):
            text = unit * 50_000
            page = fit_page({"fulltext": text, "offset": 5, "has_more": False, "next_offset": None})
            self.assertLessEqual(result_bytes(page), MAX_RESPONSE_BYTES)
            self.assertEqual(page["fulltext"], text[:len(page["fulltext"])])
            if page["has_more"]:
                self.assertEqual(page["next_offset"], 5 + len(page["fulltext"]))
        with self.assertRaises(ValueError):
            fit_page({"title": "x" * MAX_RESPONSE_BYTES})

    def test_list_stops_reading_when_full(self):
        def generate():
            yield {"title": "A" * 50_000}
            yield {"title": "B" * 50_000}
            self.fail("over-read after budget exhausted")
        page = result_page(generate(), 50, 37)
        self.assertEqual(page[-1]["next_result_offset"], 38)
        self.assertLessEqual(result_bytes(page), MAX_RESPONSE_BYTES)

    def test_all_42_links_remain_reachable(self):
        ids = [row["doc_id"] for row in queries._rows(
            "SELECT doc_id FROM law_forarbeten WHERE sfs='1974:371' ORDER BY doc_id")]
        self.assertEqual(len(ids), 42)
        for size in (6000, 50_000, 10**9):
            seen = []
            while True:
                batch = queries.get_forarbeten_for_law("1974:371", True, size, offset=len(seen))
                self.assertLessEqual(result_bytes(batch), MAX_RESPONSE_BYTES)
                for item in batch:
                    seen.append(item["doc_id"])
                    if item["has_more"]:
                        self.assertEqual(item["next_offset"], len(item["fulltext"]))
                if "next_result_offset" not in batch[-1]:
                    break
                self.assertEqual(batch[-1]["next_result_offset"], len(seen))
                self.assertLess(len(seen), 42)
            self.assertEqual(seen, ids)

    def test_all_150_encoded_uris_resolve_offline(self):
        seen = set()
        missing = []
        while True:
            batch = queries.search_forarbeten("", limit=50, offset=len(seen))
            self.assertLessEqual(result_bytes(batch), MAX_RESPONSE_BYTES)
            for item in batch:
                uri = urlsplit(item["resource_uri"])
                self.assertEqual((uri.scheme, uri.netloc), ("adfall", "forarbete"))
                segment = uri.path[1:]
                self.assertNotIn("/", segment)
                first = queries.forarbete_resource(segment)
                self.assertEqual(first["doc_id"], item["doc_id"])
                self.assertNotIn(first["doc_id"], seen)
                seen.add(first["doc_id"])
                if not first["has_fulltext"]:
                    self.assertIsNone(first["fulltext"])
                    self.assertIn("error", first)
                    missing.append(item["doc_id"])
            if "next_result_offset" not in batch[-1]:
                break
            self.assertEqual(batch[-1]["next_result_offset"], len(seen))
        self.assertEqual(len(seen), 150)
        self.assertEqual(missing, ["prop/2016/17:1"])

    def test_largest_document_from_start_to_final_character(self):
        key = "prop/1986/87:100"
        with closing(queries._connect()) as conn:
            self.assertEqual(conn.execute("SELECT length(fulltext) FROM forarbeten WHERE doc_id=?",
                                          (key,)).fetchone()[0], 27_781_821)
            for offset in (0, 8191, 21_786_311, 27_781_820):
                page = queries.get_forarbete(key, offset, 50_000)
                self.assertLessEqual(result_bytes(page), MAX_RESPONSE_BYTES)
                text = page["fulltext"]
                expected = conn.execute("SELECT substr(fulltext, ?, ?) FROM forarbeten WHERE doc_id=?",
                                        (offset + 1, len(text), key)).fetchone()[0]
                self.assertEqual(text, expected)
                if page["has_more"]:
                    self.assertEqual(page["next_offset"], offset + len(text))
                else:
                    self.assertEqual(offset + len(text), page["total_chars"])
            self.assertEqual(len(text), 1)
        for args in [(key, -1), (key, 27_781_821), (key, 0, 0), ("unknown", 0)]:
            self.assertIn("error", queries.get_forarbete(*args))

    def test_metadata_and_late_pages_with_small_sqlite_limit(self):
        real_connect = queries._connect

        def limited():
            conn = real_connect()
            conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 500_000)
            return conn

        with patch.object(queries, "_connect", limited):
            self.assertTrue(queries.get_forarbete("prop/1986/87:100", 26_000_000)["fulltext"])
            self.assertEqual(len(queries.get_forarbeten_for_law("1974:371")), 42)
            self.assertTrue(queries.get_law("LAS", offset=106_000)["fulltext"])

    def test_all_search_tools_can_continue(self):
        for query, text, key in (
            (queries.find_cases_by_law, "LAS", "malnummer"),
            (queries.search_ad_cases, "uppsägning", "malnummer"),
            (queries.search_law_text, "arbetsgivare", "sfs"),
            (queries.search_forarbeten, "anställningsskydd", "doc_id"),
            (queries.get_forarbeten_for_law, "LAS", "doc_id"),
        ):
            with self.subTest(tool=query.__name__):
                a = query(text, limit=2)
                b = query(text, limit=2, offset=a[-1]["next_result_offset"])
                combined = query(text, limit=4)
                self.assertEqual([x[key] for x in a + b], [x[key] for x in combined])
                self.assertEqual(len({x[key] for x in combined}), 4)

    def test_four_missing_law_links(self):
        for alias, long_name, sfs, extra in [
            ("DiskL", "diskrimineringslagen", "2008:567", "AD 2021 nr 27"),
            ("FLL", "föräldraledighetslagen", "1995:584", "AD 2022 nr 4"),
        ]:
            hits = queries.find_cases_by_law(alias, limit=50)
            self.assertEqual(hits, queries.find_cases_by_law(sfs, limit=50))
            self.assertEqual(hits, queries.find_cases_by_law(long_name, limit=50))
            self.assertTrue({"AD 2020 nr 53", extra}.issubset({h["malnummer"] for h in hits}))

    def test_input_limits(self):
        for query in (queries.search_ad_cases, queries.search_law_text, queries.search_forarbeten):
            for value in ("x" * 513, "a " * 33, "a\x00b"):
                with self.assertRaises(ValueError):
                    query(value)
            with self.assertRaises(ValueError):
                query("AD", offset=2**64)


class DeploymentTests(unittest.TestCase):
    def test_unknown_transport_and_invalid_port_or_path(self):
        for fn, key, values in [
            (server_port, "PORT", ["-1", "65536", "abc", "0"]),
            (http_path, "ADFALL_MCP_PATH", ["/ready", "health/", "/", "a b", "a?b"]),
            (transport_name, "ADFALL_TRANSPORT", ["http", "unknown", ""]),
        ]:
            for value in values:
                with patch.dict(os.environ, {key: value}), self.assertRaises(ValueError):
                    fn()
        with patch.dict(os.environ, {"ADFALL_TRANSPORT": "streamable-http", "PORT": "8001",
                                     "ADFALL_MCP_PATH": "other"}):
            self.assertEqual((transport_name(), server_port(), http_path()), ("streamable-http", 8001, "/other"))

    def test_worker_signatures_for_all_tools_and_resources(self):
        for func in (queries.database_stats, queries.search_ad_cases, queries.get_ad_case,
                     queries.find_cases_by_law, queries.search_law_text, queries.get_law,
                     queries.get_forarbeten_for_law, queries.search_forarbeten, queries.get_forarbete,
                     queries.case_resource, queries.law_resource, queries.forarbete_resource):
            wrapped = async_tool(func)
            self.assertTrue(inspect.iscoroutinefunction(wrapped))
            self.assertEqual(inspect.signature(wrapped, eval_str=True), inspect.signature(func, eval_str=True))

    def test_concurrent_lookup_during_real_fts(self):
        started = threading.Event()
        gate = threading.Event()
        original = queries._connect

        def slow_connection():
            conn = original()
            def trace(statement):
                if "forarbeten_fts MATCH" in statement:
                    started.set()
                    gate.wait(5)
            conn.set_trace_callback(trace)
            return conn

        async def run():
            slow = asyncio.create_task(async_tool(queries.search_forarbeten)("budget", limit=5))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                quick = async_tool(queries.search_ad_cases)
                lookups = await asyncio.wait_for(asyncio.gather(
                    *(quick(f"AD 2026:{n}") for n in range(1, 11))
                ), timeout=2)
                self.assertFalse(slow.done())
                self.assertEqual([row[0]["malnummer"] for row in lookups],
                                 [f"AD 2026 nr {i}" for i in range(1, 11)])
            finally:
                gate.set()
                self.assertEqual(len(await slow), 5)

        with patch.object(queries, "_connect", slow_connection):
            asyncio.run(run())
