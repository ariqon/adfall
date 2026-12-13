"""Offline install and indexing checks. No writes to the working database."""

import lzma
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from db_validation import REQUIRED_REFERENCES, validate_database
from optimize_database import optimize_database, verify_indexes
from prepare_database import ARCHIVE, prepare_database


class InstallationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.db = cls.root / "AD test.db"
        # A renamed copy of the bundled base must receive the supplement too.
        copied = cls.root / "renamed.xz"
        shutil.copyfile(ARCHIVE, copied)
        if not prepare_database(copied, cls.db):
            raise AssertionError("Expected new snapshot")

    def test_installs_searchable_snapshot(self):
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM domar").fetchone()[0], 2671)
            self.assertIsNotNone(conn.execute(
                "SELECT rowid FROM domar_fts WHERE domar_fts MATCH 'uppsägning' LIMIT 1"
            ).fetchone())

    def test_all_searchable_texts_have_positional_indexes(self):
        with closing(sqlite3.connect(self.db)) as conn:
            schema = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE name LIKE '%_fts'"))
            self.assertIn("detail=full", schema["domar_fts"])
            self.assertIn("detail=full", schema["laws_fts"])
            self.assertIn("detail=full", schema["forarbeten_fts"])

    def test_existing_database_is_preserved_without_requiring_archive(self):
        mtime = self.db.stat().st_mtime_ns
        self.assertFalse(prepare_database(self.root / "missing.xz", self.db))
        self.assertEqual(self.db.stat().st_mtime_ns, mtime)

    def test_bad_existing_database_is_preserved_and_reported(self):
        existing = self.root / "original.db"
        existing.write_bytes(b"untouched")
        with self.assertRaisesRegex(ValueError, "ADFALL_DB_PATH"):
            prepare_database(self.root / "missing.xz", existing)
        self.assertEqual(existing.read_bytes(), b"untouched")

    def test_stale_database_requires_explicit_custom_mode(self):
        stale = self.root / "stale.db"
        shutil.copyfile(self.db, stale)
        with closing(sqlite3.connect(stale)) as conn, conn:
            conn.execute("UPDATE domar SET datum = '2025-12-30' WHERE datum >= '2026-01-01'")
        mtime = stale.stat().st_mtime_ns
        with patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "0"}):
            with self.assertRaisesRegex(ValueError, "2025-12-30"):
                prepare_database(ARCHIVE, stale)
        self.assertEqual(stale.stat().st_mtime_ns, mtime)
        with patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "1"}):
            self.assertFalse(prepare_database(ARCHIVE, stale))

    def test_readonly_validation_with_sqlite_rows(self):
        with closing(sqlite3.connect(self.db.as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            self.assertEqual(validate_database(conn), {
                "latest_case_date": "2026-12-04", "case_index": "full",
            })
            for case, sfs in REQUIRED_REFERENCES:
                self.assertIsNotNone(conn.execute("""
                    SELECT 1 FROM domar d JOIN domar_sfs s ON d.id = s.case_id
                    WHERE d.malnummer = ? AND s.sfs = ?
                """, (case, sfs)).fetchone())

    @patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "0"})
    def test_missing_law_reference_is_detected(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("""
                DELETE FROM domar_sfs WHERE sfs = '2008:567'
                AND case_id = (SELECT id FROM domar WHERE malnummer = 'AD 2020 nr 53')
            """)
            with self.assertRaisesRegex(ValueError, "domar_sfs"):
                validate_database(conn)
            with self.assertRaisesRegex(ValueError, "domar_sfs"):
                verify_indexes(conn)
            conn.rollback()

    @patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "0"})
    def test_lost_2026_fulltext_is_detected(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE domar SET fulltext = NULL WHERE malnummer = 'AD 2026 nr 77'")
            with self.assertRaisesRegex(ValueError, "Incomplete bundled"):
                validate_database(conn)
            conn.rollback()

    @patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "0"})
    def test_incomplete_2026_metadata_is_detected(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE domar SET source_pdf_sha256 = NULL WHERE malnummer = 'AD 2026 nr 77'")
            with self.assertRaisesRegex(ValueError, "2026 supplement"):
                validate_database(conn)
            conn.rollback()

    @patch.dict(os.environ, {"ADFALL_ALLOW_CUSTOM_DB": "1"})
    def test_custom_coverage_still_requires_indexes(self):
        for table in ("domar_fts", "laws_fts", "forarbeten_fts", "domar_sfs", "document_index"):
            with self.subTest(table=table), closing(sqlite3.connect(self.db)) as conn:
                conn.execute("BEGIN")
                conn.execute(f"DROP TABLE {table}")
                with self.assertRaises((ValueError, sqlite3.Error)):
                    validate_database(conn)
                conn.rollback()

    def test_corrupt_bundled_base_does_not_publish(self):
        archive = self.root / "changed.xz"
        archive.write_bytes(lzma.compress(b"changed"))
        target = self.root / "changed.db"
        with patch("prepare_database.ARCHIVE", archive):
            with self.assertRaisesRegex(ValueError, "checksum"):
                prepare_database(archive, target)
        self.assertFalse(target.exists())

    def test_missing_archive_does_not_publish(self):
        target = self.root / "absent.db"
        with self.assertRaises(FileNotFoundError):
            prepare_database(self.root / "missing.xz", target)
        self.assertFalse(target.exists())

    def test_bad_archive_does_not_publish(self):
        archive = self.root / "bad.xz"
        archive.write_bytes(b"not XZ data")
        target = self.root / "bad.db"
        with self.assertRaises(lzma.LZMAError):
            prepare_database(archive, target)
        self.assertFalse(target.exists())

    def test_incomplete_schema_does_not_publish(self):
        archive = self.root / "empty.xz"
        archive.write_bytes(lzma.compress(b""))
        target = self.root / "empty.db"
        with self.assertRaises(sqlite3.DatabaseError):
            prepare_database(archive, target)
        self.assertFalse(target.exists())

    def test_concurrent_install_does_not_replace_first_writer(self):
        archive = self.root / "race.xz"
        archive.write_bytes(lzma.compress(b""))
        target = self.root / "race.db"
        def simulate_race(staged):
            shutil.copyfile(self.db, staged)
            target.write_bytes(b"first")

        with patch("prepare_database.optimize_database", side_effect=simulate_race):
            with self.assertRaises(FileExistsError):
                prepare_database(archive, target)
        self.assertEqual(target.read_bytes(), b"first")

    def test_missing_source_not_created_by_optimizer(self):
        missing = self.root / "missing.db"
        with self.assertRaises(sqlite3.OperationalError):
            optimize_database(missing)
        self.assertFalse(missing.exists())

    def test_detects_mismatch_between_text_and_index(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE domar SET titel='changedtoken' WHERE id = (SELECT MIN(id) FROM domar)")
            with self.assertRaises(sqlite3.DatabaseError):
                verify_indexes(conn)
            conn.rollback()

    def test_failed_index_verification_rolls_back_rebuild(self):
        copy = self.root / "rollback.db"
        shutil.copyfile(self.db, copy)
        with closing(sqlite3.connect(copy)) as conn:
            conn.execute("DROP INDEX idx_domar_malnummer_nocase")
            before = conn.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
        with patch("optimize_database.verify_indexes", side_effect=ValueError("test failure")):
            with self.assertRaisesRegex(ValueError, "test failure"):
                optimize_database(copy)
        # Compare logical state, since free pages can change on SQLite rollback.
        with closing(sqlite3.connect(copy)) as conn:
            self.assertEqual(conn.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall(), before)
            verify_indexes(conn)


if __name__ == "__main__":
    unittest.main()
