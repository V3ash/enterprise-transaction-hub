"""Immutable contracts and deterministic serialization for the adapter runtime."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol


class SerializationError(TypeError):
    """Raised when a source value has no explicit, portable JSON encoding."""


def utc_text(value: datetime) -> str:
    """Serialize an aware timestamp in stable UTC form."""

    if value.tzinfo is None or value.utcoffset() is None:
        raise SerializationError("datetime values must include a timezone")
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def json_value(value: Any) -> Any:
    """Convert supported database values without a lossy ``default=str`` fallback."""

    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if value != value or value in {float("inf"), float("-inf")}:
            raise SerializationError("non-finite floating-point values are not supported")
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise SerializationError("non-finite decimal values are not supported")
        return format(value, "f")
    if isinstance(value, datetime):
        return utc_text(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes):
        return {"encoding": "base64", "value": base64.b64encode(value).decode("ascii")}
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for key, nested in value.items():
            if not isinstance(key, str):
                raise SerializationError("object keys must be strings")
            result[key] = json_value(nested)
        return result
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [json_value(nested) for nested in value]
    raise SerializationError(f"unsupported source value type: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    """Return a cross-run stable JSON representation used for hashes and JSON Lines."""

    return json.dumps(
        json_value(value),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True, order=True)
class KeysetCursor:
    changed_at: datetime
    tie_breaker: str

    def __post_init__(self) -> None:
        if self.changed_at.tzinfo is None or self.changed_at.utcoffset() is None:
            raise ValueError("cursor changed_at must include a timezone")

    def as_dict(self) -> dict[str, str]:
        return {"changed_at": utc_text(self.changed_at), "tie_breaker": self.tie_breaker}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> KeysetCursor:
        changed_at = datetime.fromisoformat(
            str(value["changed_at"]).strip().replace("Z", "+00:00")
        )
        return cls(changed_at=changed_at.astimezone(UTC), tie_breaker=str(value["tie_breaker"]))


@dataclass(frozen=True, slots=True)
class FetchedRecord:
    cursor: KeysetCursor
    row: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class SourceEnvelope:
    envelope_version: int
    event_id: str
    event_type: str
    source_schema_version: int
    canonical_schema_version: int
    source_system: str
    source_transaction_id: str
    customer_id: str
    correlation_id: str
    occurred_at: str
    source_changed_at: str
    payload: Mapping[str, Any]
    raw_payload: Mapping[str, Any]
    raw_payload_sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "envelope_version": self.envelope_version,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "source_schema_version": self.source_schema_version,
            "schema_version": self.canonical_schema_version,
            "source_system": self.source_system,
            "source_transaction_id": self.source_transaction_id,
            "customer_id": self.customer_id,
            "correlation_id": self.correlation_id,
            "occurred_at": self.occurred_at,
            "source_changed_at": self.source_changed_at,
            "payload": self.payload,
            "raw_payload": self.raw_payload,
            "raw_payload_sha256": self.raw_payload_sha256,
        }


@dataclass(frozen=True, slots=True)
class RejectedRecord:
    source_system: str
    cursor: KeysetCursor
    source_changed_at: str
    reasons: tuple[str, ...]
    raw_payload: Mapping[str, Any]
    raw_payload_sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_system": self.source_system,
            "cursor": self.cursor.as_dict(),
            "source_changed_at": self.source_changed_at,
            "reasons": list(self.reasons),
            "raw_payload": self.raw_payload,
            "raw_payload_sha256": self.raw_payload_sha256,
        }


@dataclass(frozen=True, slots=True)
class PublishReceipt:
    batch_id: str
    location: str
    content_sha256: str
    accepted_count: int
    rejected_count: int


@dataclass(frozen=True, slots=True)
class VersionedCheckpoint:
    version: int
    cursor: KeysetCursor
    last_batch_id: str | None = None
    last_content_sha256: str | None = None


@dataclass(frozen=True, slots=True)
class RunReport:
    source_system: str
    started_at: str
    completed_at: str
    upper_bound: KeysetCursor | None
    batches: int
    accepted: int
    rejected: int
    rejection_percent: float
    quality_passed: bool
    final_cursor: KeysetCursor


class DatabasePageReader(Protocol):
    def capture_upper_bound(self) -> KeysetCursor | None: ...

    def fetch_page(
        self, after: KeysetCursor, through: KeysetCursor, limit: int
    ) -> tuple[FetchedRecord, ...]: ...


class RowMapper(Protocol):
    def map(
        self, row: Mapping[str, Any], *, source_changed_at: datetime
    ) -> SourceEnvelope: ...


class BatchSink(Protocol):
    def publish(
        self,
        *,
        source_system: str,
        schema_version: int,
        batch_id: str,
        start_cursor: KeysetCursor,
        end_cursor: KeysetCursor,
        accepted: Sequence[SourceEnvelope],
        rejected: Sequence[RejectedRecord],
    ) -> PublishReceipt: ...


class CheckpointStore(Protocol):
    def load(self, initial_cursor: KeysetCursor) -> VersionedCheckpoint: ...

    def compare_and_set(
        self, expected_version: int, checkpoint: VersionedCheckpoint
    ) -> None: ...


class PathFactory(Protocol):
    def __call__(self) -> Path: ...
