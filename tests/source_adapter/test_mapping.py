from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from transaction_source_adapter.mapping import ManifestRowMapper, RecordMappingError


def source_row() -> dict[str, object]:
    return {
        "transaction_id": "CORE-1001",
        "customer_id": "CUST-001",
        "account_id": "ACC-001",
        "transaction_at": datetime(
            2026, 7, 21, 8, 15, tzinfo=timezone(timedelta(hours=2))
        ),
        "posted_at": "2026-07-21T06:16:00Z",
        "updated_at": "2026-07-21T06:20:00Z",
        "amount": Decimal("-249.9500"),
        "currency": "zar",
        "direction": "D",
        "description": "Weekly supermarket shop",
        "merchant_name": "Example Market",
        "merchant_category_code": "5411",
        "correlation_id": "CORR-1001",
    }


def test_mapper_builds_stable_envelope_and_preserves_approved_raw_row(manifest) -> None:
    mapper = ManifestRowMapper(manifest)
    source_changed_at = datetime(2026, 7, 21, 6, 20, tzinfo=timezone.utc)
    original = source_row()
    reordered = dict(reversed(tuple(original.items())))

    first = mapper.map(original, source_changed_at=source_changed_at)
    second = mapper.map(reordered, source_changed_at=source_changed_at)

    assert first.event_id == second.event_id
    assert first.raw_payload_sha256 == second.raw_payload_sha256
    assert first.occurred_at == "2026-07-21T06:15:00Z"
    assert first.payload["amount"] == "249.9500"
    assert first.payload["currency"] == "ZAR"
    assert first.payload["direction"] == "DEBIT"
    assert first.raw_payload["amount"] == "-249.9500"
    assert first.source_system == manifest.source_system
    assert first.source_changed_at == "2026-07-21T06:20:00Z"


def test_event_id_is_retry_stable_but_changes_for_a_source_correction(manifest) -> None:
    mapper = ManifestRowMapper(manifest)
    changed_at = datetime(2026, 7, 21, 6, 20, tzinfo=timezone.utc)
    original = source_row()

    first = mapper.map(original, source_changed_at=changed_at)
    retry = mapper.map(dict(original), source_changed_at=changed_at)
    correction = dict(original)
    correction["amount"] = Decimal("251.00")
    correction["updated_at"] = "2026-07-21T06:25:00Z"
    corrected = mapper.map(
        correction,
        source_changed_at=datetime(2026, 7, 21, 6, 25, tzinfo=timezone.utc),
    )

    assert retry.event_id == first.event_id
    assert retry.raw_payload_sha256 == first.raw_payload_sha256
    assert corrected.source_transaction_id == first.source_transaction_id
    assert corrected.event_id != first.event_id
    assert corrected.raw_payload_sha256 != first.raw_payload_sha256


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("amount", "0", "finite and non-zero"),
        ("currency", "RAND", "three-letter"),
        ("direction", "SIDEWAYS", "not recognized"),
        ("transaction_at", "not-a-time", "ISO-8601"),
        ("customer_id", "", "customer_id is required"),
    ],
)
def test_mapper_rejects_invalid_business_values(
    manifest, field: str, value: object, expected: str
) -> None:
    row = source_row()
    row[field] = value

    with pytest.raises(RecordMappingError, match=expected):
        ManifestRowMapper(manifest).map(
            row,
            source_changed_at=datetime(2026, 7, 21, 6, 20, tzinfo=timezone.utc),
        )
