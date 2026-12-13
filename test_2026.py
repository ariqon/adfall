"""Public snapshot acceptance checks, including original section boundaries."""

import re
import tempfile
import unittest
from pathlib import Path

import adfall_queries as server
from snapshot_2026 import SUPPLEMENT, load_cases


class PublicArchiveTests(unittest.TestCase):
    def test_supplement_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            corrupt = Path(tmp) / "corrupt.xz"
            corrupt.write_bytes(SUPPLEMENT.read_bytes()[:-1])
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_cases(corrupt)

    def test_coverage_and_originals(self):
        stats = server.database_stats()
        self.assertEqual((stats["total_cases"], stats["cases_with_fulltext"]), (2671, 594))
        cases = server._rows("SELECT * FROM domar WHERE datum >= '2026-01-01'")
        self.assertEqual(len(cases), 77)
        self.assertEqual(sum(r["anonymiserad"] for r in cases), 8)
        self.assertEqual(sum(r["refererad"] for r in cases), 33)
        self.assertEqual(sum(r["source_pages"] or 0 for r in cases), 1098)
        self.assertEqual(len({r["source_pdf_sha256"] for r in cases if r["fulltext"]}), 41)
        self.assertEqual(len({r["docket"] for r in cases}), 77)

    def test_all_new_citations_and_date_ranges(self):
        for number in range(1, 78):
            reference = f"AD 2026 nr {number}"
            for query in (f"AD 2026:{number}", f"AD {number}/26"):
                with self.subTest(query=query):
                    hits = server.search_ad_cases(query, 2026, 2026)
                    self.assertEqual([x["malnummer"] for x in hits], [reference])
                    self.assertEqual(server.get_ad_case(query)["malnummer"], reference)
        self.assertEqual(server.search_ad_cases("AD 2026:78"), [])
        self.assertEqual(server.search_ad_cases("AD 2026:70", year_to=2025), [])
        self.assertEqual(server.search_ad_cases(year_from=2027, year_to=2026), [])
        self.assertEqual(server.search_ad_cases(limit=1)[0]["malnummer"], "AD 2026 nr 77")

    def test_original_date_discrepancy(self):
        case = server.get_ad_case("AD 2026:19")
        self.assertEqual(case["datum"], "2026-03-11")
        self.assertEqual(case["source_date"], "2025-03-11")
        self.assertIn("date_warning", case)
        self.assertIn("date_warning", server.search_ad_cases("AD 19/26")[0])

    def test_source_links_and_missing_pdf(self):
        rows = [r for r in load_cases(SUPPLEMENT) if not r["fulltext"]]
        self.assertEqual(len(rows), 36)
        for expected in rows:
            case = server.get_ad_case(expected["malnummer"], include_fulltext=True)
            self.assertEqual(case["text_status"], "metadata")
            self.assertFalse(case["has_fulltext"])
            self.assertIsNone(case["fulltext"])
            self.assertEqual(case["url"], expected["url"])
            self.assertEqual(case["source_ref"], case["url"])
            self.assertIn("error", server.get_ad_case(case["malnummer"], section="domslut"))

    def test_all_sections_and_appended_documents(self):
        count = decisions = 0
        for row in load_cases(SUPPLEMENT):
            if not row["fulltext"]:
                continue
            name, text = row["malnummer"], row["fulltext"]
            with self.subTest(case=name):
                case = server.get_ad_case(name)
                self.assertEqual(case["source_ref"], row["source_ref"])
                self.assertTrue(case["source_ref"].endswith(".pdf"))
                self.assertEqual(case["document_type"], row["document_type"])
                pieces = []
                for section in ("domskäl", "domslut"):
                    offset = 0
                    while True:
                        page = server.get_ad_case(name, offset=offset, section=section)
                        self.assertNotIn("error", page)
                        if not offset:
                            if section == "domskäl":
                                start = page["section_start"]
                            self.assertTrue(page["fulltext"].startswith(page["original_heading"] + "\n"))
                        pieces.append(page["fulltext"])
                        if not page["has_more"]:
                            break
                        offset = page["next_offset"]
                panel = re.search(r"^Ledam(?:ot|öter):", text, re.M).start()
                self.assertEqual("".join(pieces), text[start:panel])
                count += 1
                decisions += case["document_type"] == "Beslut"
        self.assertEqual((count, decisions), (41, 5))

    def test_safeguards_for_ambiguous_headers(self):
        text = server._scalar("SELECT fulltext FROM domar WHERE malnummer='AD 2026 nr 70'")
        for altered in (text.replace("DOMSLUT\n", "DOMSLUT\nDOMSLUT\n", 1),
                        text.split("Ledamöter:")[0],
                        text.replace("DOMSLUT\n", "TINGSRÄTT\nDOMSLUT\n", 1)):
            self.assertIn("error", server.read_case_text(altered, section="domslut"))

    def test_masking_before_indexing(self):
        rows = server._rows("SELECT * FROM domar WHERE datum >= '2026-01-01' AND fulltext IS NOT NULL")
        self.assertEqual(sum(r["redacted_emails"] for r in rows), 4)
        for row in rows:
            self.assertEqual(row["fulltext"].count("[e-post borttagen]"), row["redacted_emails"])
            self.assertNotRegex(row["fulltext"], r"@(?!(?:dom|arbetsdomstolen)\.se\b)")
            self.assertEqual("text_note" in server.get_ad_case(row["malnummer"]), bool(row["redacted_emails"]))

    def test_domain_terms_and_filters(self):
        for term, number in (("skyddsombud", 70), ("amfetamin", 21), ("arbetstillstånd", 52),
                             ("företagsrekonstruktion", 57), ("kollektiva uppsägningar", 40)):
            cases = server.search_ad_cases(term, 2026, 2026, limit=50)
            self.assertIn(f"AD 2026 nr {number}", [x["malnummer"] for x in cases])
            self.assertTrue(all(x["datum"].startswith("2026") for x in cases))
        self.assertEqual(len(server.search_ad_cases(year_from=2026, refererad=True, limit=50)), 33)
        self.assertEqual(len(server.search_ad_cases(year_from=2026, anonymiserad=True, limit=50)), 8)

    def test_sfs_and_explicit_statute_name(self):
        mbl = server.find_cases_by_law("MBL", 50)
        self.assertEqual(mbl, server.find_cases_by_law("1976: 580", 50))
        identifiers = {r["malnummer"] for r in mbl}
        for number in (38, 40, 76):
            self.assertIn(f"AD 2026 nr {number}", identifiers)
        self.assertEqual(server.find_cases_by_law("1982:8"), [])
        self.assertEqual(server.get_law("SFS 1982: 80", False)["sfs"], "1982:80")
