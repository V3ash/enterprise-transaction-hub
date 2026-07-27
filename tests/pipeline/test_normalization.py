from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from transaction_hub_pipeline import (
    Direction,
    SourceSystem,
    TransactionCategory,
    TransactionValidationError,
    normalize_transaction,
)


INGESTED_AT = datetime(2026, 7, 20, 5, 0, tzinfo=timezone.utc)


def source_a_payload() -> dict[str, object]:
    return {
        "transaction_id": "A-1001",
        "customer_id": "CUST-001",
        "account_id": "ACC-001",
        "booked_at": "2026-07-19T08:30:00+02:00",
        "amount": {"value": "249.95", "currency": "zar"},
        "direction": "DEBIT",
        "merchant": {"name": "Checkers Rosebank", "mcc": "5411"},
        "description": "Weekly supermarket shop",
    }


def source_b_payload() -> dict[str, str]:
    return {
        "id": "B-2001",
        "customer_id": "CUST-001",
        "account_ref": "ACC-001",
        "timestamp": "2026-07-19T06:30:00Z",
        "signed_amount": "-249.95",
        "currency": "ZAR",
        "counterparty": "Checkers Rosebank",
        "merchant_category_code": "5411",
        "narrative": "Weekly supermarket shop",
    }


def test_normalizes_source_a_to_strict_canonical_model() -> None:
    transaction = normalize_transaction(
        SourceSystem.SOURCE_A,
        source_a_payload(),
        ingested_at=INGESTED_AT,
        source_file="abfss://landing/source_a/001.jsonl",
    )

    assert transaction.source_system is SourceSystem.SOURCE_A
    assert transaction.source_transaction_id == "A-1001"
    assert transaction.amount == Decimal("249.95")
    assert transaction.currency == "ZAR"
    assert transaction.direction is Direction.DEBIT
    assert transaction.category is TransactionCategory.GROCERIES
    assert transaction.category_rule_id == "groceries.mcc"
    assert transaction.occurred_at == datetime(2026, 7, 19, 6, 30, tzinfo=timezone.utc)
    assert transaction.signed_amount == Decimal("-249.95")
    assert len(transaction.transaction_id) == 36


def test_normalizes_source_b_and_infers_direction_from_signed_amount() -> None:
    transaction = normalize_transaction(
        "source_b", source_b_payload(), ingested_at=INGESTED_AT
    )

    assert transaction.source_system is SourceSystem.SOURCE_B
    assert transaction.account_id == "ACC-001"
    assert transaction.amount == Decimal("249.95")
    assert transaction.direction is Direction.DEBIT
    assert transaction.merchant_name == "Checkers Rosebank"
    assert transaction.category is TransactionCategory.GROCERIES


def test_canonical_id_and_payload_hash_do_not_depend_on_mapping_order() -> None:
    original = source_a_payload()
    reordered = dict(reversed(tuple(original.items())))

    first = normalize_transaction("source_a", original, ingested_at=INGESTED_AT)
    second = normalize_transaction("source_a", reordered, ingested_at=INGESTED_AT)

    assert first.transaction_id == second.transaction_id
    assert first.source_payload_hash == second.source_payload_hash


@pytest.mark.parametrize(
    ("mutation", "expected_issue"),
    [
        ({"customer_id": ""}, "customer_id is required"),
        ({"booked_at": "2026-07-19T08:30:00"}, "booked_at must include a timezone"),
        ({"direction": "SIDEWAYS"}, "direction is not recognized"),
    ],
)
def test_rejects_unsafe_source_a_values(
    mutation: dict[str, object], expected_issue: str
) -> None:
    payload = source_a_payload()
    payload.update(mutation)

    with pytest.raises(TransactionValidationError) as error:
        normalize_transaction("source_a", payload, ingested_at=INGESTED_AT)

    assert expected_issue in error.value.issues


def test_rejects_zero_and_non_finite_amounts() -> None:
    for invalid in ("0", "NaN", "Infinity"):
        payload = source_b_payload()
        payload["signed_amount"] = invalid
        with pytest.raises(TransactionValidationError):
            normalize_transaction("source_b", payload, ingested_at=INGESTED_AT)


def test_rejects_unknown_source() -> None:
    with pytest.raises(TransactionValidationError, match="unsupported source system"):
        normalize_transaction(
            "mystery_feed", source_a_payload(), ingested_at=INGESTED_AT
        )


def test_enforces_serving_contract_lengths_before_publish() -> None:
    payload = source_a_payload()
    payload["customer_id"] = "C" * 65

    with pytest.raises(TransactionValidationError, match="customer_id must not exceed"):
        normalize_transaction("source_a", payload, ingested_at=INGESTED_AT)
