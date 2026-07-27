from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from transaction_source_adapter.database import DatabaseReaderError, DbApiKeysetReader
from transaction_source_adapter.models import KeysetCursor


def _database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE approved (transaction_id TEXT, updated_at TEXT, amount TEXT)"
        )
        connection.executemany(
            "INSERT INTO approved VALUES (?, ?, ?)",
            (
                ("A", "2026-07-21T06:00:00Z", "1.00"),
                ("B", "2026-07-21T06:00:00Z", "2.00"),
                ("C", "2026-07-21T07:00:00Z", "3.00"),
            ),
        )


def test_keyset_reader_uses_tie_breaker_without_gaps(tmp_path: Path) -> None:
    path = tmp_path / "source.db"
    _database(path)
    reader = DbApiKeysetReader(
        connection_factory=lambda: sqlite3.connect(path),
        approved_object="approved",
        selected_columns=("transaction_id", "updated_at", "amount"),
        watermark_column="updated_at",
        tie_breaker_column="transaction_id",
    )
    start = KeysetCursor(datetime(1970, 1, 1, tzinfo=timezone.utc), "")
    upper = reader.capture_upper_bound()

    assert upper == KeysetCursor(datetime(2026, 7, 21, 7, tzinfo=timezone.utc), "C")
    with sqlite3.connect(path) as connection:
        connection.executemany(
            "INSERT INTO approved VALUES (?, ?, ?)",
            (
                ("D", "2026-07-21T07:00:00Z", "4.00"),
                ("E", "2026-07-21T08:00:00Z", "5.00"),
            ),
        )
    first = reader.fetch_page(start, upper, 1)
    second = reader.fetch_page(first[-1].cursor, upper, 1)
    third = reader.fetch_page(second[-1].cursor, upper, 1)
    assert [page[0].row["transaction_id"] for page in (first, second, third)] == [
        "A",
        "B",
        "C",
    ]
    assert reader.fetch_page(third[-1].cursor, upper, 1) == ()


def test_reader_rejects_duplicate_cursor_split_at_page_boundary(tmp_path: Path) -> None:
    path = tmp_path / "source.db"
    _database(path)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO approved VALUES (?, ?, ?)",
            ("A", "2026-07-21T06:00:00Z", "duplicate-cursor"),
        )
    reader = DbApiKeysetReader(
        connection_factory=lambda: sqlite3.connect(path),
        approved_object="approved",
        selected_columns=("transaction_id", "updated_at", "amount"),
        watermark_column="updated_at",
        tie_breaker_column="transaction_id",
    )
    start = KeysetCursor(datetime(1970, 1, 1, tzinfo=timezone.utc), "")
    upper = reader.capture_upper_bound()

    assert upper is not None
    with pytest.raises(DatabaseReaderError, match="unique and strictly increasing"):
        reader.fetch_page(start, upper, 1)


@pytest.mark.parametrize("unsafe", ("approved; DROP TABLE approved", "approved --"))
def test_reader_rejects_unapproved_sql_identifiers(tmp_path: Path, unsafe: str) -> None:
    with pytest.raises(ValueError, match="safe qualified identifier"):
        DbApiKeysetReader(
            connection_factory=lambda: sqlite3.connect(tmp_path / "unused.db"),
            approved_object=unsafe,
            selected_columns=("transaction_id", "updated_at"),
            watermark_column="updated_at",
            tie_breaker_column="transaction_id",
        )
