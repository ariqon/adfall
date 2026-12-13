"""Statute indexing tests. Use in-memory SQLite without a server or a snapshot."""

import sqlite3
import unittest

from db_validation import LAW_ALIASES
from optimize_database import _index_law_references


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE domar (id INTEGER PRIMARY KEY, lagrum TEXT)")

    def references(self, wording):
        self.conn.execute("DELETE FROM domar")
        self.conn.execute("INSERT INTO domar(lagrum) VALUES (?)", (wording,))
        _index_law_references(self.conn)
        return [r[0] for r in self.conn.execute("SELECT sfs FROM domar_sfs ORDER BY sfs")]

    def test_explicit_statute_names_and_abbreviations(self):
        for wording in ("1 § diskrimineringslagen och 16 § föräldraledighetslagen",
                        "DiskL och FLL", "FLL, DiskL, 1995:584 och 2008: 567"):
            self.assertEqual(self.references(wording), ["1995:584", "2008:567"])

    def test_aliases_are_searchable_as_indexed(self):
        for alias, number in LAW_ALIASES.items():
            with self.subTest(alias=alias):
                self.assertEqual(self.references(alias.upper().replace(" ", "\u00a0")), [number])

    def test_no_partial_matches(self):
        for wording in (None, "", "föräldraledighetslagens", "särdiskrimineringslagen",
                        "klass", "inDiskL", "FLLX"):
            self.assertEqual(self.references(wording), [])

    def test_explicit_alternate_number_is_not_rewritten(self):
        self.assertEqual(self.references("föräldraledighetslagen (1978: 410)"), ["1978:410"])


if __name__ == "__main__":
    unittest.main()
