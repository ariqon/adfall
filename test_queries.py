"""Offline regression checks against the bundled snapshot."""

import sqlite3
import unittest
from contextlib import closing

import adfall_queries as server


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
        self.assertEqual(server.search_ad_cases(limit=0), [{**hits[0], "next_result_offset": 1}])
        self.assertEqual(hits[-1]["next_result_offset"], 50)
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
