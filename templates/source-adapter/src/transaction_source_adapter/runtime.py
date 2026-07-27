"""Publish-before-checkpoint adapter orchestration with deterministic retries."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime

from .manifest import SourceManifest
from .mapping import RecordMappingError
from .models import (
    BatchSink,
    CheckpointStore,
    DatabasePageReader,
    RejectedRecord,
    RowMapper,
    RunReport,
    VersionedCheckpoint,
    canonical_json,
    json_value,
    sha256_json,
    utc_text,
)


class AdapterRuntimeError(RuntimeError):
    """Raised when extraction cannot continue without risking gaps or corruption."""


def _batch_id(
    source_system: str,
    schema_version: int,
    start_cursor: object,
    end_cursor: object,
) -> str:
    material = canonical_json(
        {
            "source_system": source_system,
            "schema_version": schema_version,
            "start_cursor": start_cursor,
            "end_cursor": end_cursor,
        }
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]


class AdapterRunner:
    """Extract a finite cursor window and advance state only after durable publish."""

    def __init__(
        self,
        *,
        manifest: SourceManifest,
        reader: DatabasePageReader,
        mapper: RowMapper,
        sink: BatchSink,
        checkpoints: CheckpointStore,
        clock: Callable[[], datetime] | None = None,
    ):
        self._manifest = manifest
        self._reader = reader
        self._mapper = mapper
        self._sink = sink
        self._checkpoints = checkpoints
        self._clock = clock or (lambda: datetime.now(UTC))

    def run_once(self) -> RunReport:
        started_at = self._clock()
        checkpoint = self._checkpoints.load(self._manifest.initial_cursor)
        upper_bound = self._reader.capture_upper_bound()
        if upper_bound is None or upper_bound <= checkpoint.cursor:
            return RunReport(
                source_system=self._manifest.source_system,
                started_at=utc_text(started_at),
                completed_at=utc_text(self._clock()),
                upper_bound=upper_bound,
                batches=0,
                accepted=0,
                rejected=0,
                rejection_percent=0.0,
                quality_passed=True,
                final_cursor=checkpoint.cursor,
            )

        accepted_total = 0
        rejected_total = 0
        batch_count = 0
        processed_total = 0
        while checkpoint.cursor < upper_bound:
            page = self._reader.fetch_page(
                checkpoint.cursor, upper_bound, self._manifest.batch_size
            )
            if not page:
                raise AdapterRuntimeError(
                    "source returned no rows before the captured upper bound; "
                    "watermark ordering or source mutation is unsafe"
                )
            end_cursor = page[-1].cursor
            if end_cursor <= checkpoint.cursor:
                raise AdapterRuntimeError("source page did not advance the checkpoint")
            processed_total += len(page)
            if processed_total > self._manifest.expected_max_records_per_run:
                raise AdapterRuntimeError(
                    "source exceeded expected_max_records_per_run; stop and review volume"
                )

            accepted = []
            rejected = []
            for record in page:
                # This is the record's source-change cursor, not the wall-clock landing time.
                # It remains byte-identical across publish-before-checkpoint retries. The
                # production landing/Lakeflow boundary must stamp its own ingestion timestamp.
                source_changed_at = record.cursor.changed_at
                try:
                    accepted.append(
                        self._mapper.map(
                            record.row, source_changed_at=source_changed_at
                        )
                    )
                except RecordMappingError as exc:
                    raw_payload = json_value(dict(record.row))
                    rejected.append(
                        RejectedRecord(
                            source_system=self._manifest.source_system,
                            cursor=record.cursor,
                            source_changed_at=utc_text(source_changed_at),
                            reasons=exc.issues,
                            raw_payload=raw_payload,
                            raw_payload_sha256=sha256_json(raw_payload),
                        )
                    )

            batch_id = _batch_id(
                self._manifest.source_system,
                self._manifest.canonical_schema_version,
                checkpoint.cursor.as_dict(),
                end_cursor.as_dict(),
            )
            receipt = self._sink.publish(
                source_system=self._manifest.source_system,
                schema_version=self._manifest.canonical_schema_version,
                batch_id=batch_id,
                start_cursor=checkpoint.cursor,
                end_cursor=end_cursor,
                accepted=accepted,
                rejected=rejected,
            )
            new_checkpoint = VersionedCheckpoint(
                version=checkpoint.version + 1,
                cursor=end_cursor,
                last_batch_id=receipt.batch_id,
                last_content_sha256=receipt.content_sha256,
            )
            self._checkpoints.compare_and_set(checkpoint.version, new_checkpoint)
            checkpoint = new_checkpoint
            accepted_total += len(accepted)
            rejected_total += len(rejected)
            batch_count += 1

        total = accepted_total + rejected_total
        rejection_percent = (rejected_total / total * 100.0) if total else 0.0
        return RunReport(
            source_system=self._manifest.source_system,
            started_at=utc_text(started_at),
            completed_at=utc_text(self._clock()),
            upper_bound=upper_bound,
            batches=batch_count,
            accepted=accepted_total,
            rejected=rejected_total,
            rejection_percent=rejection_percent,
            quality_passed=rejection_percent <= self._manifest.max_rejected_percent,
            final_cursor=checkpoint.cursor,
        )
