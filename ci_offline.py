"""Rebuild the snapshot in a temporary directory, never loading a transport."""

import os
import sys
import tempfile
import unittest
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    os.environ.pop("ADFALL_ALLOW_CUSTOM_DB", None)
    # Check syntax in every module, including the adapter, without importing it.
    for source in sorted(root.glob("*.py")):
        compile(source.read_bytes(), str(source), "exec")
    with tempfile.TemporaryDirectory(prefix="adfall-offline-") as tmp:
        target = Path(tmp) / "snapshot.sqlite"
        os.environ["ADFALL_DB_PATH"] = str(target)
        from prepare_database import ARCHIVE, prepare_database

        if not prepare_database(ARCHIVE, target):
            raise RuntimeError("Expected a fresh database")
        modules = sorted(p.stem for p in root.glob("test_*.py") if p.stem != "test_server")
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if "mcp_server" in sys.modules or "mcp" in sys.modules:
            raise RuntimeError("Offline tests must not load a transport")
        return int(not result.wasSuccessful() or bool(result.skipped))


if __name__ == "__main__":
    sys.exit(main())
