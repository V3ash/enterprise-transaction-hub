"""Map reviewed database columns into the Transaction Hub event envelope."""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .manifest import SourceManifest
from .models import SourceEnvelope, json_value, sha256_json, utc_text

_EVENT_NAMESPACE = uuid.UUID("9d9e4223-c727-4e22-863c-78318410ec9b")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


class RecordMappingError(ValueError):
    """A safely cursor-addressable record that must be sent to quarantine."""

    def __init__(self, issues: list[str] | tuple[str, ...]):
        self.issues = tuple(issues)
        super().__init__("; ".join(self.issues))


def _required(row: Mapping[str, Any], column: str, field: str) -> Any:
    value = row.get(column)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise RecordMappingError([f"{field} is required"])
    return value


def _text(value: Any, field: str, *, maximum: int) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, uuid.UUID)):
        raise RecordMappingError([f"{field} must be text"])
    result = str(value).strip()
    if not result:
        raise RecordMappingError([f"{field} is required"])
    if len(result) > maximum:
        raise RecordMappingError([f"{field} must not exceed {maximum} characters"])
    return result


def _optional_text(value: Any, field: str, *, maximum: int) -> str | None:
    if value is None or value == "":
        return None
    return _text(value, field, maximum=maximum)


def _datetime(value: Any, field: str, source_timezone: str) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise RecordMappingError([f"{field} must be an ISO-8601 timestamp"]) from exc
    else:
        raise RecordMappingError([f"{field} must be an ISO-8601 timestamp"])
    if result.tzinfo is None or result.utcoffset() is None:
        try:
            result = result.replace(tzinfo=ZoneInfo(source_timezone))
        except ZoneInfoNotFoundError as exc:
            raise RecordMappingError(["source timezone is not recognized"]) from exc
    return result.astimezone(UTC)


def _decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise RecordMappingError([f"{field} must be a decimal number"])
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise RecordMappingError([f"{field} must be a decimal number"]) from exc
    if not result.is_finite() or result == 0:
        raise RecordMappingError([f"{field} must be finite and non-zero"])
    return result


def _direction(value: Any, amount: Decimal) -> str:
    if value is None or value == "":
        return "DEBIT" if amount < 0 else "CREDIT"
    normalized = str(value).strip().upper()
    aliases = {
        "D": "DEBIT",
        "DBIT": "DEBIT",
        "DEBIT": "DEBIT",
        "C": "CREDIT",
        "CRDT": "CREDIT",
        "CREDIT": "CREDIT",
    }
    if normalized not in aliases:
        raise RecordMappingError(["direction is not recognized"])
    return aliases[normalized]


class ManifestRowMapper:
    """Configuration-driven mapping for ordinary transaction tables or views.

    A complex source can replace this class while retaining the reader, runner, sink,
    checkpoint, and envelope contracts.
    """

    def __init__(self, manifest: SourceManifest):
        self._manifest = manifest

    def map(
        self, row: Mapping[str, Any], *, source_changed_at: datetime
    ) -> SourceEnvelope:
        fields = self._manifest.field_map
        source_transaction_id = _text(
            _required(row, fields["source_transaction_id"], "source_transaction_id"),
            "source_transaction_id",
            maximum=128,
        )
        customer_id = _text(
            _required(row, fields["customer_id"], "customer_id"),
            "customer_id",
            maximum=64,
        )
        account_id = _text(
            _required(row, fields["account_id"], "account_id"),
            "account_id",
            maximum=64,
        )
        occurred_at = _datetime(
            _required(row, fields["occurred_at"], "occurred_at"),
            "occurred_at",
            self._manifest.source_timezone,
        )
        amount = _decimal(_required(row, fields["amount"], "amount"), "amount")
        currency = _text(
            _required(row, fields["currency"], "currency"),
            "currency",
            maximum=64,
        ).upper()
        if not _CURRENCY.fullmatch(currency):
            raise RecordMappingError(["currency must be a three-letter uppercase code"])
        direction = _direction(row.get(fields["direction"]), amount)
        description = _text(
            _required(row, fields["description"], "description"),
            "description",
            maximum=512,
        )
        posted_at = None
        if "posted_at" in fields and row.get(fields["posted_at"]) not in {None, ""}:
            posted_at = utc_text(
                _datetime(
                    row[fields["posted_at"]],
                    "posted_at",
                    self._manifest.source_timezone,
                )
            )
        merchant_name = (
            _optional_text(
                row.get(fields["merchant_name"]), "merchant_name", maximum=256
            )
            if "merchant_name" in fields
            else None
        )
        merchant_category_code = (
            _optional_text(
                row.get(fields["merchant_category_code"]),
                "merchant_category_code",
                maximum=4,
            )
            if "merchant_category_code" in fields
            else None
        )
        if merchant_category_code is not None and not re.fullmatch(
            r"\d{4}", merchant_category_code
        ):
            raise RecordMappingError(
                ["merchant_category_code must contain four digits"]
            )

        raw_payload = json_value(dict(row))
        raw_payload_hash = sha256_json(raw_payload)
        event_id = str(
            uuid.uuid5(
                _EVENT_NAMESPACE,
                "|".join(
                    (
                        self._manifest.source_system,
                        str(self._manifest.source_schema_version),
                        source_transaction_id,
                        raw_payload_hash,
                    )
                ),
            )
        )
        correlation_id = event_id
        if "correlation_id" in fields:
            correlation_id = (
                _optional_text(
                    row.get(fields["correlation_id"]),
                    "correlation_id",
                    maximum=128,
                )
                or event_id
            )
        payload = {
            "account_id": account_id,
            "amount": format(abs(amount), "f"),
            "currency": currency,
            "direction": direction,
            "description": description,
            "merchant_name": merchant_name,
            "merchant_category_code": merchant_category_code,
            "posted_at": posted_at,
            "transaction_at": utc_text(occurred_at),
        }
        return SourceEnvelope(
            envelope_version=1,
            event_id=event_id,
            event_type=self._manifest.event_type,
            source_schema_version=self._manifest.source_schema_version,
            canonical_schema_version=self._manifest.canonical_schema_version,
            source_system=self._manifest.source_system,
            source_transaction_id=source_transaction_id,
            customer_id=customer_id,
            correlation_id=correlation_id,
            occurred_at=utc_text(occurred_at),
            source_changed_at=utc_text(source_changed_at),
            payload=payload,
            raw_payload=raw_payload,
            raw_payload_sha256=raw_payload_hash,
        )
