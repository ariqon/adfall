"""Offline install and indexing checks. No writes to the working database."""

import lzma
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from optimize_database import optimize_database, verify_indexes
from prepare_database import ARCHIVE, prepare_database


class InstallationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.db = cls.root / "AD test.db"
        if not prepare_database(ARCHIVE, cls.db):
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
        existing = self.root / "original.db"
        existing.write_bytes(b"untouched")
        self.assertFalse(prepare_database(self.root / "missing.xz", existing))
        self.assertEqual(existing.read_bytes(), b"untouched")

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
