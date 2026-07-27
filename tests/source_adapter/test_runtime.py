from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from transaction_source_adapter.database import DbApiKeysetReader
from transaction_source_adapter.filesystem import (
    FileBatchSink,
    FileCheckpointStore,
    LandingIntegrityError,
)
from transaction_source_adapter.mapping import ManifestRowMapper
from transaction_source_adapter.models import KeysetCursor, VersionedCheckpoint
from transaction_source_adapter.runtime import AdapterRunner, AdapterRuntimeError


def _source_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE approved_transactions_v1 (
                transaction_id TEXT PRIMARY KEY,
                customer_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                transaction_at TEXT NOT NULL,
                posted_at TEXT,
                updated_at TEXT NOT NULL,
                amount TEXT NOT NULL,
                currency TEXT NOT NULL,
                direction TEXT NOT NULL,
                description TEXT NOT NULL,
                merchant_name TEXT,
                merchant_category_code TEXT,
                correlation_id TEXT
            )
            """
        )
        connection.executemany(
            "INSERT INTO approved_transactions_v1 VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    "CORE-1001",
                    "CUST-001",
                    "ACC-001",
                    "2026-07-21T06:15:00Z",
                    None,
                    "2026-07-21T06:19:00Z",
                    "10.00",
                    "ZAR",
                    "DEBIT",
                    "First",
                    None,
                    None,
                    "CORR-1",
                ),
                (
                    "CORE-1002",
                    "CUST-001",
                    "ACC-001",
                    "2026-07-21T06:16:00Z",
                    None,
                    "2026-07-21T06:20:00Z",
                    "20.00",
                    "ZAR",
                    "CREDIT",
                    "Second",
                    None,
                    None,
                    "CORR-2",
                ),
                (
                    "CORE-INVALID",
                    "CUST-001",
                    "ACC-001",
                    "2026-07-21T07:00:00Z",
                    None,
                    "2026-07-21T07:05:00Z",
                    "0",
                    "ZAR",
                    "DEBIT",
                    "Invalid",
                    None,
                    None,
                    "CORR-3",
                ),
            ),
        )


def _runner(
    manifest,
    database: Path,
    landing: Path,
    checkpoint: object,
    *,
    sink: object | None = None,
) -> AdapterRunner:
    reader = DbApiKeysetReader(
        connection_factory=lambda: sqlite3.connect(database),
        approved_object=manifest.approved_object,
        selected_columns=manifest.selected_columns,
        watermark_column=manifest.watermark_column,
        tie_breaker_column=manifest.tie_breaker_column,
    )
    return AdapterRunner(
        manifest=manifest,
        reader=reader,
        mapper=ManifestRowMapper(manifest),
        sink=sink or FileBatchSink(landing),
        checkpoints=checkpoint,
    )


def test_runner_publishes_accepts_rejections_and_checkpoint_in_order(
    manifest, tmp_path: Path
) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    checkpoint_path = tmp_path / "checkpoint.json"
    _source_database(database)
    configured = replace(manifest, batch_size=2)
    store = FileCheckpointStore(checkpoint_path)

    report = _runner(configured, database, landing, store).run_once()

    assert report.batches == 2
    assert report.accepted == 2
    assert report.rejected == 1
    assert report.rejection_percent == pytest.approx(100 / 3)
    assert report.quality_passed is False
    assert report.final_cursor.tie_breaker == "CORE-INVALID"
    assert len(list(landing.rglob("accepted.jsonl"))) == 2
    assert len(list(landing.rglob("rejected.jsonl"))) == 2
    accepted_documents = [
        json.loads(line)
        for path in landing.rglob("accepted.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    rejected_documents = [
        json.loads(line)
        for path in landing.rglob("rejected.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert {
        item["source_transaction_id"]: item["source_changed_at"]
        for item in accepted_documents
    } == {
        "CORE-1001": "2026-07-21T06:19:00Z",
        "CORE-1002": "2026-07-21T06:20:00Z",
    }
    assert [item["source_changed_at"] for item in rejected_documents] == [
        "2026-07-21T07:05:00Z"
    ]
    assert all("ingested_at" not in item for item in accepted_documents)
    assert all("rejected_at" not in item for item in rejected_documents)
    saved = store.load(configured.initial_cursor)
    assert saved.version == 2
    assert saved.cursor == report.final_cursor

    empty = _runner(configured, database, landing, store).run_once()
    assert empty.batches == 0
    assert empty.accepted == 0
    assert empty.final_cursor == report.final_cursor


def test_runner_stops_before_publish_when_run_volume_limit_is_exceeded(
    manifest, tmp_path: Path
) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    checkpoint_path = tmp_path / "checkpoint.json"
    _source_database(database)
    configured = replace(
        manifest,
        batch_size=2,
        expected_max_records_per_run=1,
        max_rejected_percent=100.0,
    )
    store = FileCheckpointStore(checkpoint_path)

    with pytest.raises(AdapterRuntimeError, match="expected_max_records_per_run"):
        _runner(configured, database, landing, store).run_once()

    assert not landing.exists()
    assert not checkpoint_path.exists()


class _FailBeforeCheckpoint:
    def __init__(self, initial: KeysetCursor):
        self._checkpoint = VersionedCheckpoint(version=0, cursor=initial)

    def load(self, initial_cursor: KeysetCursor) -> VersionedCheckpoint:
        return self._checkpoint

    def compare_and_set(
        self, expected_version: int, checkpoint: VersionedCheckpoint
    ) -> None:
        raise RuntimeError("simulated crash after durable publish")


def test_publish_before_checkpoint_retry_is_byte_identical(manifest, tmp_path: Path) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    checkpoint_path = tmp_path / "checkpoint.json"
    _source_database(database)
    configured = replace(manifest, batch_size=10, max_rejected_percent=100.0)

    with pytest.raises(RuntimeError, match="simulated crash"):
        _runner(
            configured,
            database,
            landing,
            _FailBeforeCheckpoint(configured.initial_cursor),
        ).run_once()
    published_before_retry = {
        path.relative_to(landing): path.read_bytes()
        for path in landing.rglob("*")
        if path.is_file()
    }
    assert {path.name for path in published_before_retry} == {
        "accepted.jsonl",
        "rejected.jsonl",
        "manifest.json",
    }

    report = _runner(
        configured,
        database,
        landing,
        FileCheckpointStore(checkpoint_path),
    ).run_once()
    assert report.batches == 1
    assert report.accepted == 2
    assert report.rejected == 1
    assert len(list(landing.rglob("manifest.json"))) == 1
    assert {
        path.relative_to(landing): path.read_bytes()
        for path in landing.rglob("*")
        if path.is_file()
    } == published_before_retry


class _FailingSink:
    def publish(self, **_kwargs):
        raise RuntimeError("simulated publish failure")


class _TrackingCheckpoint:
    def __init__(self, initial: KeysetCursor):
        self._checkpoint = VersionedCheckpoint(version=0, cursor=initial)
        self.compare_calls = 0

    def load(self, initial_cursor: KeysetCursor) -> VersionedCheckpoint:
        return self._checkpoint

    def compare_and_set(
        self, expected_version: int, checkpoint: VersionedCheckpoint
    ) -> None:
        self.compare_calls += 1


def test_publish_failure_never_advances_checkpoint(manifest, tmp_path: Path) -> None:
    database = tmp_path / "source.db"
    _source_database(database)
    checkpoints = _TrackingCheckpoint(manifest.initial_cursor)

    with pytest.raises(RuntimeError, match="simulated publish failure"):
        _runner(
            manifest,
            database,
            tmp_path / "landing",
            checkpoints,
            sink=_FailingSink(),
        ).run_once()

    assert checkpoints.compare_calls == 0


def test_retry_detects_source_mutation_in_same_cursor_range(manifest, tmp_path: Path) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    _source_database(database)
    configured = replace(manifest, batch_size=10, max_rejected_percent=100.0)

    with pytest.raises(RuntimeError, match="simulated crash"):
        _runner(
            configured,
            database,
            landing,
            _FailBeforeCheckpoint(configured.initial_cursor),
        ).run_once()
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE approved_transactions_v1 SET amount = ? WHERE transaction_id = ?",
            ("999.00", "CORE-1001"),
        )

    with pytest.raises(LandingIntegrityError, match="landed or source data may have changed"):
        _runner(
            configured,
            database,
            landing,
            FileCheckpointStore(tmp_path / "checkpoint.json"),
        ).run_once()


@pytest.mark.parametrize("mutation", ("tamper", "delete", "extra"))
def test_retry_detects_tampering_in_landed_content(
    manifest, tmp_path: Path, mutation: str
) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    _source_database(database)
    configured = replace(manifest, batch_size=10, max_rejected_percent=100.0)

    with pytest.raises(RuntimeError, match="simulated crash"):
        _runner(
            configured,
            database,
            landing,
            _FailBeforeCheckpoint(configured.initial_cursor),
        ).run_once()
    batch_path = next(landing.rglob("manifest.json")).parent
    if mutation == "tamper":
        accepted_path = batch_path / "accepted.jsonl"
        accepted_path.write_bytes(accepted_path.read_bytes() + b"{\"tampered\":true}\n")
    elif mutation == "delete":
        (batch_path / "rejected.jsonl").unlink()
    else:
        (batch_path / "unexpected.txt").write_text("unexpected", encoding="utf-8")

    with pytest.raises(
        LandingIntegrityError,
        match="landed or source data may have changed|unexpected or missing",
    ):
        _runner(
            configured,
            database,
            landing,
            FileCheckpointStore(tmp_path / "checkpoint.json"),
        ).run_once()


def test_retry_rejects_changed_page_boundary(manifest, tmp_path: Path) -> None:
    database = tmp_path / "source.db"
    landing = tmp_path / "landing"
    _source_database(database)
    configured = replace(manifest, batch_size=2, max_rejected_percent=100.0)

    with pytest.raises(RuntimeError, match="simulated crash"):
        _runner(
            configured,
            database,
            landing,
            _FailBeforeCheckpoint(configured.initial_cursor),
        ).run_once()
    with sqlite3.connect(database) as connection:
        connection.execute(
            "INSERT INTO approved_transactions_v1 VALUES "
            "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "CORE-1001A",
                "CUST-001",
                "ACC-001",
                "2026-07-21T06:15:30Z",
                None,
                "2026-07-21T06:20:00Z",
                "15.00",
                "ZAR",
                "DEBIT",
                "Inserted during retry window",
                None,
                None,
                "CORR-1A",
            ),
        )

    with pytest.raises(LandingIntegrityError, match="competing immutable batch"):
        _runner(
            configured,
            database,
            landing,
            FileCheckpointStore(tmp_path / "checkpoint.json"),
        ).run_once()
