"""Allowlisted, parameterized keyset extraction through a Python DB-API driver."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from .models import FetchedRecord, KeysetCursor, utc_text

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_QUALIFIED_IDENTIFIER = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){0,2}$"
)


class DatabaseReaderError(RuntimeError):
    """Raised when safe incremental extraction cannot proceed."""


def _timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise DatabaseReaderError("watermark values must be ISO-8601 timestamps") from exc
    else:
        raise DatabaseReaderError("watermark values must be timestamps")
    if result.tzinfo is None or result.utcoffset() is None:
        raise DatabaseReaderError("watermark values must include a timezone")
    return result.astimezone(UTC)


class DbApiKeysetReader:
    """Read a finite window with ``(watermark, stable key)`` pagination.

    The supplied factory must return a new Python DB-API connection. The built-in
    SQL shape supports SQLite/PostgreSQL/MySQL-style ``LIMIT`` syntax. Override this
    reader for SQL Server, Oracle, or native CDC/LSN extraction.
    """

    def __init__(
        self,
        *,
        connection_factory: Callable[[], Any],
        approved_object: str,
        selected_columns: tuple[str, ...],
        watermark_column: str,
        tie_breaker_column: str,
        paramstyle: str = "qmark",
    ):
        if not _QUALIFIED_IDENTIFIER.fullmatch(approved_object):
            raise ValueError("approved_object is not a safe qualified identifier")
        for identifier in (*selected_columns, watermark_column, tie_breaker_column):
            if not _IDENTIFIER.fullmatch(identifier):
                raise ValueError(f"unsafe SQL identifier: {identifier}")
        if paramstyle not in {"qmark", "format"}:
            raise ValueError("paramstyle must be qmark or format")
        self._connection_factory = connection_factory
        self._approved_object = approved_object
        self._selected_columns = selected_columns
        self._watermark_column = watermark_column
        self._tie_breaker_column = tie_breaker_column
        self._placeholder = "?" if paramstyle == "qmark" else "%s"

    def capture_upper_bound(self) -> KeysetCursor | None:
        query = (
            f"SELECT {self._watermark_column}, {self._tie_breaker_column} "
            f"FROM {self._approved_object} "
            f"ORDER BY {self._watermark_column} DESC, "
            f"{self._tie_breaker_column} DESC LIMIT 1"
        )
        with (
            closing(self._connection_factory()) as connection,
            closing(connection.cursor()) as cursor,
        ):
            cursor.execute(query)
            row = cursor.fetchone()
        if row is None:
            return None
        return KeysetCursor(changed_at=_timestamp(row[0]), tie_breaker=str(row[1]))

    def fetch_page(
        self, after: KeysetCursor, through: KeysetCursor, limit: int
    ) -> tuple[FetchedRecord, ...]:
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        if through < after:
            raise ValueError("upper bound must not be before the current checkpoint")
        marker = self._placeholder
        query = (
            f"SELECT {', '.join(self._selected_columns)} "
            f"FROM {self._approved_object} "
            f"WHERE ({self._watermark_column} > {marker} OR "
            f"({self._watermark_column} = {marker} AND "
            f"{self._tie_breaker_column} > {marker})) "
            f"AND ({self._watermark_column} < {marker} OR "
            f"({self._watermark_column} = {marker} AND "
            f"{self._tie_breaker_column} <= {marker})) "
            f"ORDER BY {self._watermark_column}, {self._tie_breaker_column} "
            f"LIMIT {marker}"
        )
        # Fetch one lookahead row. Without it, duplicate composite cursors split exactly at
        # a page boundary would be silently skipped by the next strict ``after`` predicate.
        parameters = (
            utc_text(after.changed_at),
            utc_text(after.changed_at),
            after.tie_breaker,
            utc_text(through.changed_at),
            utc_text(through.changed_at),
            through.tie_breaker,
            limit + 1,
        )
        with (
            closing(self._connection_factory()) as connection,
            closing(connection.cursor()) as cursor,
        ):
            cursor.execute(query, parameters)
            names = tuple(item[0] for item in cursor.description)
            rows = cursor.fetchall()
        result: list[FetchedRecord] = []
        previous_cursor = after
        for raw_row in rows:
            row: Mapping[str, Any] = dict(zip(names, raw_row, strict=True))
            record = FetchedRecord(
                cursor=KeysetCursor(
                    changed_at=_timestamp(row[self._watermark_column]),
                    tie_breaker=str(row[self._tie_breaker_column]),
                ),
                row=row,
            )
            if record.cursor <= previous_cursor:
                raise DatabaseReaderError(
                    "composite keyset cursor must be unique and strictly increasing; "
                    "use a stable unique tie-breaker"
                )
            if record.cursor > through:
                raise DatabaseReaderError("source returned a row beyond the captured upper bound")
            result.append(record)
            previous_cursor = record.cursor
        return tuple(result[:limit])
