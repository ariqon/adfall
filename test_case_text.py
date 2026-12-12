"""Section and paging regressions. Run python -m unittest test_case_text."""

import os
from pathlib import Path
import sqlite3
import unittest

from case_text import read_case_text


_JUDGMENT = (
    "ARBETSDOMSTOLEN Dom nr 12/24\r\nYrkanden\r\nParten yrkar bifall.\r\n"
    "Domskäl\r\nAD:s bedömning.\r\nDomslut\r\nAD avslår.\r\nLedamöter: N.N.\r\n"
)


class PagingTests(unittest.TestCase):
    def test_lossless_unicode_pages(self):
        source = "Å😀\t \r\n \n"
        for offset, char in enumerate(source):
            page = read_case_text(source, offset=offset, chars=1)
            self.assertEqual(page["fulltext"], char)
            more = offset < len(source) - 1
            self.assertEqual(page["has_more"], more)
            self.assertEqual(page["next_offset"], offset + 1 if more else None)

    def test_character_cap_with_continuation(self):
        page = read_case_text("A" * 50_001, chars=100_000)
        self.assertEqual(page["next_offset"], 50_000)
        self.assertEqual(len(page["fulltext"]), 50_000)

    def test_bad_arguments_and_missing_source(self):
        for args in [(None,), ("",), ("a", "annat"), ("a", "fulltext", -1),
                     ("a", "fulltext", 1), ("a", "fulltext", 0, 0)]:
            result = read_case_text(*args)
            self.assertIn("error", result)
            self.assertIsNone(result["fulltext"])
            self.assertFalse(result["has_more"])

    def test_section_offsets_are_relative_to_section(self):
        page = read_case_text(_JUDGMENT, "DOMSKAL", 9, 2)
        self.assertEqual(page["section"], "domskäl")
        self.assertEqual(page["section_start"], _JUDGMENT.index("Domskäl"))
        self.assertEqual(page["fulltext"], "AD")
        self.assertEqual(page["next_offset"], 11)

    def test_skip_appended_judgment_and_dissent(self):
        text = _JUDGMENT + "Skiljaktig mening\nBilaga\nDomskäl\nB.\nDomslut\nBifall."
        self.assertEqual(read_case_text(text, "domslut")["fulltext"], "Domslut\r\nAD avslår.\r\n")

    def test_ambiguous_documents_require_manual_review(self):
        for text in (
            _JUDGMENT.replace("ARBETSDOMSTOLEN", "TINGSRÄTT"),
            _JUDGMENT.replace("Domskäl", "Domslut\nYrkande.\nDomskäl"),
            _JUDGMENT.replace("Domskäl", "Bilaga\nDomskäl"),
            _JUDGMENT.replace("Domskäl", "SKARABORGS TINGSRÄTT\nDomskäl"),
            _JUDGMENT.replace("AD avslår.", ""),
            _JUDGMENT.split("Ledamöter")[0],
        ):
            for section in ("domskäl", "domslut"):
                self.assertIn("error", read_case_text(text, section))


class RealCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(os.getenv("ADFALL_DB_PATH", Path(__file__).with_name("arbetsdomstolen.db")))
        if not path.is_file():
            raise unittest.SkipTest("Prepare the local database before running corpus tests")
        cls.db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)

    def case(self, name):
        return self.db.execute("SELECT fulltext FROM domar WHERE malnummer=?", (name,)).fetchone()[0]

    def test_all_documents_round_trip(self):
        count = 0
        for name, text in self.db.execute("SELECT malnummer, fulltext FROM domar WHERE length(fulltext)>0"):
            pieces = []
            offset = 0
            while True:
                page = read_case_text(text, offset=offset)
                self.assertEqual(page["total_chars"], len(text), name)
                pieces.append(page["fulltext"])
                if not page["has_more"]:
                    self.assertIsNone(page["next_offset"])
                    break
                self.assertEqual(page["next_offset"], offset + len(page["fulltext"]))
                offset = page["next_offset"]
            self.assertEqual("".join(pieces), text, name)
            count += 1
        self.assertGreaterEqual(count, 553)

    def test_late_ruling_is_reachable(self):
        page = read_case_text(self.case("AD 2024 nr 103"), "domslut")
        self.assertEqual(page["section_start"], 68_408)
        self.assertTrue(page["fulltext"].startswith("Domslut\n1. Arbetsdomstolen avslår"))

    def test_dissent_excluded(self):
        page = read_case_text(self.case("AD 2024 nr 11"), "domslut")
        self.assertEqual(page["section_start"], 81_959)
        self.assertNotIn("Ledamöter:", page["fulltext"])
        self.assertNotIn("Överröstade", page["fulltext"])

    def test_appeal_ignores_district_court(self):
        text = self.case("AD 2025 nr 23")
        self.assertIn("\nDOMSLUT\n", text)
        result = read_case_text(text, "domslut")
        self.assertLess(result["section_start"], text.index("Ledamöter:"))
        self.assertNotIn("DOMSLUT", result["fulltext"])

    def test_decision_with_appended_ruling_returns_error(self):
        text = self.case("AD 2025 nr 81")
        self.assertIn("\nDOMSLUT\n", text)
        self.assertIn("error", read_case_text(text, "domslut"))

    def test_reasons_stop_at_ruling(self):
        text = self.case("AD 2024 nr 103")
        page = read_case_text(text, "domskäl", chars=50_000)
        self.assertEqual(page["fulltext"], text[text.index("\nDomskäl\n")+1:text.index("\nDomslut\n")+1])
