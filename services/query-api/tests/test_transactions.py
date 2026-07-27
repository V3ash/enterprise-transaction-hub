from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_list_filters_sorts_and_paginates_transactions(
    client: TestClient, transaction_factory
) -> None:
    transaction_factory(
        posted_at=datetime(2026, 7, 10, 10, 0, tzinfo=UTC),
        amount=Decimal("75.00"),
        category="Travel",
    )
    newest = transaction_factory(
        posted_at=datetime(2026, 7, 12, 10, 0, tzinfo=UTC),
        amount=Decimal("250.00"),
        category="Travel",
    )
    transaction_factory(
        posted_at=datetime(2026, 7, 11, 10, 0, tzinfo=UTC),
        customer_id="customer-2",
        category="Travel",
    )
    transaction_factory(category="Groceries")

    response = client.get(
        "/api/v1/transactions",
        params={
            "customer_id": "customer-1",
            "category": "Travel",
            "page": 1,
            "page_size": 1,
            "sort_by": "posted_at",
            "sort_order": "desc",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["pagination"] == {
        "page": 1,
        "page_size": 1,
        "total_items": 2,
        "total_pages": 2,
    }
    assert [item["id"] for item in body["items"]] == [newest.id]


def test_list_supports_range_direction_currency_and_source_filters(
    client: TestClient, transaction_factory
) -> None:
    matching = transaction_factory(
        posted_at=datetime(2026, 7, 15, 12, 0, tzinfo=UTC),
        amount=Decimal("350.25"),
        currency="USD",
        source="card-platform",
        direction="credit",
    )
    transaction_factory(
        posted_at=datetime(2026, 7, 15, 12, 0, tzinfo=UTC),
        amount=Decimal("350.25"),
        currency="USD",
        source="card-platform",
        direction="debit",
    )

    response = client.get(
        "/api/v1/transactions",
        params={
            "from": "2026-07-15T00:00:00Z",
            "to": "2026-07-16T00:00:00Z",
            "min_amount": "300",
            "max_amount": "400",
            "currency": "usd",
            "source": "card-platform",
            "direction": "credit",
        },
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [matching.id]


def test_get_transaction_and_not_found_error(client: TestClient, transaction_factory) -> None:
    transaction = transaction_factory(amount=Decimal("19.9900"))

    found = client.get(f"/api/v1/transactions/{transaction.id}")
    missing = client.get(
        "/api/v1/transactions/missing-id", headers={"X-Correlation-ID": "lookup-404"}
    )

    assert found.status_code == 200
    assert found.json()["source_transaction_id"] == transaction.source_transaction_id
    assert Decimal(found.json()["amount"]) == Decimal("19.9900")
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {
            "code": "transaction_not_found",
            "message": "Transaction 'missing-id' was not found.",
            "correlation_id": "lookup-404",
            "details": [],
        }
    }


def test_invalid_cross_field_filters_use_error_contract(client: TestClient) -> None:
    amount_response = client.get(
        "/api/v1/transactions", params={"min_amount": "20", "max_amount": "10"}
    )
    date_response = client.get(
        "/api/v1/transactions",
        params={"from": "2026-07-20T00:00:00Z", "to": "2026-07-19T00:00:00Z"},
    )
    naive_date_response = client.get(
        "/api/v1/transactions", params={"from": "2026-07-20T00:00:00"}
    )

    assert amount_response.status_code == 422
    assert amount_response.json()["error"]["code"] == "invalid_filter"
    assert amount_response.json()["error"]["details"][0]["field"] == "min_amount"
    assert date_response.status_code == 422
    assert date_response.json()["error"]["details"][0]["field"] == "from"
    assert naive_date_response.status_code == 422


def test_configured_page_size_limit_is_enforced(client: TestClient) -> None:
    response = client.get("/api/v1/transactions?page_size=51")

    assert response.status_code == 422
    assert response.json()["error"]["details"][0] == {
        "field": "page_size",
        "issue": "page_size must not exceed 50.",
    }
