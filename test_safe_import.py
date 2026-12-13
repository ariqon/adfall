"""Offline regression tests. No network, server, or pre-existing database needed."""

import importlib
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from extract_pdf_text import verified_pages
from fetch_all_details import BASE_URL, get_cases_to_fetch
from fix_old_urls import update_urls_in_db
from maintenance import fill_missing_details, insert_cases, maintenance_copy, staged_copy

SCHEMA = Path(__file__).with_name("arbetsdomstolen.db.sql").read_text(encoding="utf-8")
SCHEMA += """
    ALTER TABLE domar ADD COLUMN fulltext TEXT;
    ALTER TABLE domar ADD COLUMN source_name TEXT;
    ALTER TABLE domar ADD COLUMN source_ref TEXT;
    ALTER TABLE domar ADD COLUMN pdf_path TEXT;
"""
NAME = "AD 2013 nr 1"
PATH = "/sv/meddelade-domar/arkiverade-domar/2013/2013-01-16-ad-2013-nr-1/"
CASE = (NAME, "2013-01-16", "Granskad", PATH, True, False)


class SafeImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source.db"
        self.output = Path(tmp.name) / "next.db"
        with closing(sqlite3.connect(self.source)) as conn, conn:
            conn.executescript(SCHEMA)
            insert_cases(conn, [CASE])
            conn.execute("UPDATE domar SET sammanfattning='Granskad', fulltext='Alla sidor'")
        self.original = self.source.read_bytes()

    def tearDown(self):
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_importing_old_scripts_never_connects(self):
        with patch("sqlite3.connect", side_effect=AssertionError("unexpected DB access")):
            for name in ("add_2011_2019", "add_2020_2024", "populate_db", "update_summaries"):
                importlib.reload(importlib.import_module(name))

    def test_cli_requires_explicit_new_destination(self):
        with patch.object(sys, "argv", ["populate_db.py"]), redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                maintenance_copy()
        with self.assertRaises(FileExistsError), staged_copy(self.source, self.source):
            self.fail("source was opened as destination")
        journal = Path(str(self.source) + "-wal")
        with self.assertRaises(FileExistsError), staged_copy(self.source, journal):
            self.fail("a SQLite sidecar was opened as destination")

    def test_rollback_and_concurrent_publication(self):
        with self.assertRaises(sqlite3.IntegrityError), staged_copy(self.source, self.output) as conn:
            conn.execute("UPDATE domar SET datum=NULL")
        self.assertFalse(self.output.exists())
        with self.assertRaises(FileExistsError), staged_copy(self.source, self.output):
            self.output.write_bytes(b"won the race")
        self.assertEqual(self.output.read_bytes(), b"won the race")

    def test_two_imports_preserve_id_source_text_and_metadata(self):
        rows = [(NAME, "2013-01-01", "Kort", "/other", False, False),
                ("AD 2013 nr 2", "2013-01-18", "Ny", "/new", True, False)]
        with staged_copy(self.source, self.output) as conn:
            before = conn.execute("SELECT * FROM domar").fetchone()
            self.assertEqual(insert_cases(conn, rows), 1)
            self.assertEqual(insert_cases(conn, rows), 0)
        with closing(sqlite3.connect(self.output)) as db:
            self.assertEqual(db.execute("SELECT * FROM domar WHERE malnummer=?", (NAME,)).fetchone(), before)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM domar").fetchone(), (2,))

    def test_only_missing_fields_are_filled(self):
        details = {"sammanfattning": "Utdrag", "lagrum": "LAS", "parter": " ", "pdf_path": None}
        with staged_copy(self.source, self.output) as conn:
            self.assertTrue(fill_missing_details(conn, NAME, details))
            self.assertFalse(fill_missing_details(conn, NAME, details))
            self.assertEqual(conn.execute("SELECT sammanfattning, lagrum, parter FROM domar").fetchone(),
                             ("Granskad", "LAS", None))

    def test_no_fetch_for_existing_text_other_sources_or_wrong_case(self):
        with staged_copy(self.source, self.output) as conn:
            self.assertEqual(get_cases_to_fetch(conn), [])
            conn.execute("UPDATE domar SET fulltext=NULL")
            self.assertEqual(get_cases_to_fetch(conn), [(NAME, BASE_URL + PATH)])
            conn.execute("UPDATE domar SET source_name='lagen.nu'")
            self.assertEqual(get_cases_to_fetch(conn), [])
            conn.execute("UPDATE domar SET source_name='arbetsdomstolen.se', malnummer='AD 2013 nr 2'")
            self.assertEqual(get_cases_to_fetch(conn), [])

    def test_only_matching_placeholder_url_can_change(self):
        with staged_copy(self.source, self.output) as conn:
            url = BASE_URL + PATH
            self.assertEqual(update_urls_in_db(conn, {NAME: url.replace("01-16", "01-17")}), 0)
            conn.execute("UPDATE domar SET url=?", (url.replace("01-16", "01-01"),))
            self.assertEqual(update_urls_in_db(conn, {NAME: url.replace("nr-1", "nr-2")}), 0)
            self.assertEqual(update_urls_in_db(conn, {NAME: url}), 1)

    def test_pdf_requires_matching_case_and_all_pages(self):
        pdf = SimpleNamespace(pages=[Mock(), Mock()])
        pdf.pages[0].extract_text.return_value = "ARBETSDOMSTOLEN Dom nr 1/13"
        pdf.pages[1].extract_text.return_value = "Domslut"
        self.assertTrue(verified_pages(pdf, NAME, 2).endswith("Domslut"))
        with self.assertRaises(ValueError):
            verified_pages(pdf, "AD 2013 nr 11", 2)
        with self.assertRaises(ValueError):
            verified_pages(pdf, NAME, 3)
        pdf.pages[1].extract_text.return_value = " "
        with self.assertRaises(ValueError):
            verified_pages(pdf, NAME, 2)

    def test_modified_indexed_copy_rebuilds_text_and_sfs_indexes(self):
        from document_pages import document_page
        from optimize_database import optimize_database

        with patch.dict(sys.modules, {"requests": Mock(), "bs4": Mock()}):
            import import_laws_forarbeten as laws
        indexed = self.output.with_name("indexed.db")
        with staged_copy(self.source, indexed) as conn:
            laws.ensure_schema(conn)
            laws.upsert_law(conn, laws.LawDoc("2008:567", "Title", "url", "Original"))
            laws.upsert_forarbete(conn, "p", "prop", "Title", "url", "Original")
            laws.upsert_law_link(conn, "2008:567", "p", "label", "url")
        optimize_database(indexed)
        with staged_copy(indexed, self.output) as conn:
            fill_missing_details(conn, NAME, {"lagrum": "DiskL"})
            laws.upsert_forarbete(conn, "new", "prop", "Title", "url", "Uppdatering")
        with closing(sqlite3.connect(self.output)) as conn:
            self.assertEqual(conn.execute("SELECT sfs FROM domar_sfs").fetchone(), ("2008:567",))
            self.assertEqual(conn.execute("SELECT rowid FROM domar_fts WHERE domar_fts MATCH 'DiskL'").fetchone(),
                             (1,))
            self.assertEqual(document_page(conn, "forarbeten", "new")["fulltext"], "Uppdatering")

    def test_law_and_case_importers_never_replace_reviewed_records(self):
        # Only the SQL helpers are under test. Scraping packages are optional in CI.
        with patch.dict(sys.modules, {"requests": Mock(), "bs4": Mock()}):
            import import_lagennu_1993_2010 as old
            import import_laws_forarbeten as laws
            import backfill_forarbeten_from_riksdagen as backfill
        with staged_copy(self.source, self.output) as conn:
            rec = old.CaseRecord(NAME, "2013-01-01", "New", "https://lagen.nu/a", "Short")
            self.assertEqual(old.upsert_cases(conn, [rec]), (0, 0))
            laws.ensure_schema(conn)
            laws.upsert_law(conn, laws.LawDoc("1", "Title", "url", "Original"))
            laws.upsert_law(conn, laws.LawDoc("1", "Other", "other", ""))
            laws.upsert_forarbete(conn, "p", "prop", "Title", "url", "Original")
            backfill.upsert_forarbete(conn, "p", "Other", "new", "Short", "new")
            for table in ("laws", "forarbeten"):
                self.assertEqual(conn.execute(f"SELECT title, url, fulltext FROM {table}").fetchone(),
                                 ("Title", "url", "Original"))


if __name__ == "__main__":
    unittest.main()
