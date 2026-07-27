from __future__ import annotations

from datetime import datetime, timedelta, timezone

from transaction_hub_pipeline import deduplicate, normalize_transaction


BASE_TIME = datetime(2026, 7, 19, 6, 30, tzinfo=timezone.utc)


def source_a(*, source_id: str = "A-1", timestamp: str = "2026-07-19T06:30:00Z"):
    return normalize_transaction(
        "source_a",
        {
            "transaction_id": source_id,
            "customer_id": "CUST-1",
            "account_id": "ACC-1",
            "booked_at": timestamp,
            "amount": {"value": "125.50", "currency": "ZAR"},
            "direction": "DEBIT",
            "merchant": {"name": "Bean There Coffee", "mcc": "5814"},
            "description": "Coffee with client",
        },
        ingested_at=BASE_TIME,
    )


def source_b(*, source_id: str = "B-1", timestamp: str = "2026-07-19T06:33:00Z"):
    return normalize_transaction(
        "source_b",
        {
            "id": source_id,
            "customer_id": "CUST-1",
            "account_ref": "ACC-1",
            "timestamp": timestamp,
            "signed_amount": "-125.50",
            "currency": "ZAR",
            "counterparty": "Bean There Coffee",
            "merchant_category_code": "5814",
            "narrative": "Coffee with client",
        },
        ingested_at=BASE_TIME + timedelta(seconds=1),
    )


def test_cross_source_semantic_duplicate_prefers_source_a() -> None:
    result = deduplicate([source_b(), source_a()])

    assert [item.source_system.value for item in result.unique] == ["source_a"]
    assert len(result.duplicates) == 1
    assert result.duplicates[0].reason == "semantic_fingerprint"
    assert (
        result.duplicates[0].survivor_transaction_id == result.unique[0].transaction_id
    )


def test_exact_source_id_is_idempotent() -> None:
    first = source_a()
    retry = source_a()
    result = deduplicate([retry, first])

    assert len(result.unique) == 1
    assert len(result.duplicates) == 1
    assert result.duplicates[0].reason == "exact_source_id"


def test_same_business_fields_outside_tolerance_are_retained() -> None:
    result = deduplicate(
        [source_a(), source_b(timestamp="2026-07-19T06:36:00Z")],
        semantic_tolerance=timedelta(minutes=5),
    )

    assert len(result.unique) == 2
    assert not result.duplicates


def test_consecutive_events_form_same_bounded_session() -> None:
    result = deduplicate(
        [
            source_a(),
            source_b(source_id="B-1", timestamp="2026-07-19T06:34:00Z"),
            source_b(source_id="B-2", timestamp="2026-07-19T06:38:00Z"),
        ],
        semantic_tolerance=timedelta(minutes=5),
    )

    assert len(result.unique) == 1
    assert len(result.duplicates) == 2


def test_negative_tolerance_is_rejected() -> None:
    try:
        deduplicate([source_a()], semantic_tolerance=timedelta(seconds=-1))
    except ValueError as error:
        assert "must not be negative" in str(error)
    else:
        raise AssertionError("negative tolerance should fail")
