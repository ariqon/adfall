"""Offline checks for sparse UTF-8 reads on disposable SQLite fixtures."""

import sqlite3
import unittest

from case_text import read_case_text
from document_pages import build_document_index, document_page, validate_document_index


class DocumentPageTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE laws(sfs TEXT PRIMARY KEY, fulltext TEXT)")
        self.db.execute("CREATE TABLE forarbeten(doc_id TEXT PRIMARY KEY, fulltext TEXT)")

    def test_lossless_unicode_pages_and_continuation(self):
        source = ("ö😀中a\u0301\x00\r\n" * 24_321) + " \n"
        self.db.execute("INSERT INTO laws VALUES (?, ?)", ("1:1", source))
        build_document_index(self.db)
        pages = []
        offset = 0
        while True:
            page = document_page(self.db, "laws", "1:1", offset, 6161)
            pages.append(page["fulltext"])
            self.assertEqual(page["total_chars"], len(source))
            if not page["has_more"]:
                self.assertIsNone(page["next_offset"])
                break
            self.assertEqual(page["next_offset"], offset + 6161)
            offset = page["next_offset"]
        self.assertEqual("".join(pages), source)

    def test_same_limits_and_errors_as_case_pages(self):
        source = "Å😀" * 32768
        self.db.execute("INSERT INTO forarbeten VALUES (?, ?)", ("a/b", source))
        build_document_index(self.db)
        for offset, chars in ((-1, 1), (8191, 99999), (8192, 1), (0, 0), (0, -1),
                              (16384, 8192), (65535, 100), (65536, 1), (10**40, 100)):
            with self.subTest(offset=offset, chars=chars):
                page = document_page(self.db, "forarbeten", "a/b", offset, chars)
                expected = read_case_text(source, offset=offset, chars=chars)
                self.assertEqual(page, {**expected, "has_fulltext": True})

    def test_missing_and_placeholder_text(self):
        texts = [None, "", "Titel\nDokumentttext saknas.", "A" * 400 + "Dokumenttext saknas"]
        self.db.executemany("INSERT INTO forarbeten VALUES (?, ?)", enumerate(texts))
        build_document_index(self.db)
        for number in range(len(texts) + 1):  # also a missing key
            page = document_page(self.db, "forarbeten", str(number))
            self.assertFalse(page["has_fulltext"])
            self.assertFalse(page["has_more"])
            self.assertIsNone(page["fulltext"])
            self.assertIn("error", page)

    def test_vacuum_and_rebuild(self):
        self.db.execute("INSERT INTO laws VALUES ('1', 'A')")
        self.db.execute("INSERT INTO laws VALUES ('2', 'Byt radnummer')")
        self.db.execute("DELETE FROM laws WHERE sfs='1'")
        build_document_index(self.db)
        self.db.commit()
        self.db.execute("VACUUM")
        self.assertEqual(document_page(self.db, "laws", "2")["fulltext"], "Byt radnummer")
        for change in ("UPDATE laws SET fulltext='Å' WHERE sfs='2'",
                       "INSERT OR REPLACE INTO laws VALUES ('2', 'AB')"):
            self.db.execute(change)
            with self.assertRaises(ValueError):
                validate_document_index(self.db)
            with self.assertRaises(ValueError):
                document_page(self.db, "laws", "2")
            build_document_index(self.db)
        self.assertEqual(document_page(self.db, "laws", "2")["fulltext"], "AB")

    def test_large_document_under_small_sqlite_result_limit(self):
        # Even the last page must work when SQLite cannot return the 8 MB value.
        self.db.execute("INSERT INTO forarbeten VALUES ('big', hex(zeroblob(4000000)) || 'ö😀')")
        build_document_index(self.db)
        self.db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 500_000)
        with self.assertRaises(sqlite3.DataError):
            self.db.execute("SELECT fulltext FROM forarbeten").fetchone()
        self.db.execute("PRAGMA query_only=ON")
        validate_document_index(self.db)
        self.assertEqual(document_page(self.db, "forarbeten", "big", 7999999)["fulltext"], "0ö😀")

    def test_detects_malformed_index(self):
        self.db.execute("INSERT INTO laws VALUES ('1', 'Text')")
        build_document_index(self.db)
        self.db.execute("UPDATE document_index SET boundaries=x'01'")
        with self.assertRaises(ValueError):
            validate_document_index(self.db)
        with self.assertRaises(ValueError):
            document_page(self.db, "laws", "1")

    def test_table_whitelist_and_literal_key(self):
        self.db.execute("INSERT INTO laws VALUES ('1', 'Text')")
        build_document_index(self.db)
        with self.assertRaises(ValueError):
            document_page(self.db, "document_index", "1")
        self.assertFalse(document_page(self.db, "laws", "' or 1=1 --")["has_fulltext"])
