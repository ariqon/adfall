"""Lossless character pages without materializing long SQLite TEXT values."""

import codecs
import sqlite3
import struct
from typing import Any


_KEYS = {"laws": "sfs", "forarbeten": "doc_id"}
_STRIDE = 8192
_POSITION = struct.Struct(">I")  # SQLite values are smaller than 2 GiB.
_MAX_PAGE = 50_000


def _boundaries(blob: sqlite3.Blob) -> tuple[int, bytes]:
    """Record UTF-8 byte positions at character boundaries, including EOF."""
    reader = codecs.getreader("utf-8")(blob)
    positions = bytearray(_POSITION.pack(0))
    chars = size = 0
    while part := reader.read(_STRIDE, _STRIDE):
        if not chars and any(marker in part[:500] for marker in (
            "Dokumentttext saknas", "Dokumenttext saknas",
        )):
            return 0, bytes(positions)
        chars += len(part)
        size += len(part.encode("utf-8"))
        positions.extend(_POSITION.pack(size))
    if size != len(blob):
        raise ValueError("Incomplete UTF-8 document")
    return chars, bytes(positions)


def build_document_index(conn: sqlite3.Connection) -> None:
    """Rebuild in the caller's transaction. Key by stable ID, never by rowid."""
    if conn.execute("PRAGMA encoding").fetchone()[0] != "UTF-8":
        raise ValueError("Document pagination requires a UTF-8 database")
    conn.execute("DROP TABLE IF EXISTS document_index")
    conn.execute("""CREATE TABLE document_index (
        source TEXT NOT NULL, identifier TEXT NOT NULL, total_chars INTEGER NOT NULL,
        boundaries BLOB NOT NULL, PRIMARY KEY (source, identifier)
    ) WITHOUT ROWID""")
    for table, field in _KEYS.items():
        rows = conn.execute(f"SELECT rowid, {field}, fulltext IS NOT NULL FROM {table}")
        for rowid, key, present in rows:
            count, positions = 0, _POSITION.pack(0)
            if present:
                with conn.blobopen(table, "fulltext", rowid, readonly=True) as blob:
                    count, positions = _boundaries(blob)
            conn.execute("INSERT INTO document_index VALUES (?, ?, ?, ?)",
                         (table, key, count, positions))

        # Invalidate even replacements with an unchanged byte length.
        for event, operation, ref in (
            ("insert", "INSERT", "NEW"),
            ("update", f"UPDATE OF fulltext, {field}", "OLD"),
            ("delete", "DELETE", "OLD"),
        ):
            conn.execute(f"""CREATE TRIGGER IF NOT EXISTS invalidate_{table}_{event}
                AFTER {operation} ON {table} BEGIN
                    DELETE FROM document_index WHERE source='{table}' AND identifier={ref}.{field};
                END""")
    validate_document_index(conn)


def validate_document_index(conn: sqlite3.Connection) -> None:
    """Check ID coverage and index shape without scanning full texts."""
    for table, field in _KEYS.items():
        if conn.execute(f"""
            SELECT 1 FROM {table} d LEFT JOIN document_index i
              ON i.source=? AND i.identifier=d.{field}
            WHERE i.total_chars IS NULL OR i.total_chars < 0 OR
                  length(i.boundaries) != (1 + (i.total_chars + ? - 1) / ?) * ?
            LIMIT 1
        """, (table, _STRIDE, _STRIDE, _POSITION.size)).fetchone():
            raise ValueError("Missing or stale document index. Run optimize_database.py.")


def document_page(
    conn: sqlite3.Connection, table: str, key: str, offset: int = 0, chars: int = 6000,
) -> dict[str, Any]:
    """Read at most a page plus two boundary blocks, even at a very late offset."""
    if table not in _KEYS:
        raise ValueError("Unknown document table")
    first = offset // _STRIDE if 0 <= offset < 2**31 else 0
    row = conn.execute(f"""
        SELECT d.rowid, i.total_chars, substr(i.boundaries, ?, ?), substr(i.boundaries, -4)
        FROM {table} d LEFT JOIN document_index i ON i.source=? AND i.identifier=d.{_KEYS[table]}
        WHERE d.{_KEYS[table]}=?
    """, (1 + first * _POSITION.size, (_MAX_PAGE // _STRIDE + 3) * _POSITION.size, table, key)).fetchone()
    if row and row[1] is None:
        raise ValueError("Missing document index. Run optimize_database.py.")
    total = row[1] if row else 0
    page = {
        "section": "fulltext", "offset": offset, "section_start": 0 if total else None,
        "total_chars": total, "next_offset": None, "has_more": False,
        "fulltext": None, "has_fulltext": bool(total),
    }
    if not total:
        return {**page, "error": "Fulltext saknas i databasen. Kontrollera originalkällan."}
    if not 0 <= offset < total:
        return {**page, "error": f"offset måste ligga mellan 0 och {total - 1}."}
    if chars < 1:
        return {**page, "error": "Antalet tecken måste vara positivt."}

    stop = min(offset + min(chars, _MAX_PAGE), total)
    last = (stop + _STRIDE - 1) // _STRIDE
    rowid, _, boundaries, eof = row
    if len(boundaries) < (last - first + 1) * _POSITION.size:
        raise ValueError("Incomplete document index")
    start_byte = _POSITION.unpack_from(boundaries)[0]
    end_byte = _POSITION.unpack_from(boundaries, (last - first) * _POSITION.size)[0]
    expected = min(last * _STRIDE, total) - first * _STRIDE
    with conn.blobopen(table, "fulltext", rowid, readonly=True) as blob:
        if len(blob) != _POSITION.unpack(eof)[0] or not expected <= end_byte - start_byte <= 4 * expected:
            raise ValueError("Inconsistent document index")
        blob.seek(start_byte)
        text = blob.read(end_byte - start_byte).decode("utf-8")
    if len(text) != expected:
        raise ValueError("Inconsistent character boundaries")
    start = offset - first * _STRIDE
    return {
        **page, "fulltext": text[start:start + stop - offset],
        "next_offset": stop if stop < total else None, "has_more": stop < total,
    }
