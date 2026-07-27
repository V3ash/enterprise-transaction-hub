from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from transaction_query_api.models import ProjectionStatus

pytestmark = pytest.mark.integration


def test_summary_keeps_different_currencies_separate(
    client: TestClient, transaction_factory
) -> None:
    transaction_factory(
        category="Groceries", currency="ZAR", direction="debit", amount=Decimal("100")
    )
    transaction_factory(
        category="Groceries", currency="ZAR", direction="credit", amount=Decimal("25")
    )
    transaction_factory(
        category="Groceries", currency="USD", direction="debit", amount=Decimal("10")
    )
    transaction_factory(
        category="Travel", currency="ZAR", direction="debit", amount=Decimal("50")
    )

    response = client.get("/api/v1/transactions/summary?group_by=category")

    assert response.status_code == 200
    body = response.json()
    assert body["group_by"] == "category"
    buckets = {(item["group"], item["currency"]): item for item in body["buckets"]}
    assert len(buckets) == 3
    zar_groceries = buckets[("Groceries", "ZAR")]
    assert zar_groceries["transaction_count"] == 2
    assert Decimal(zar_groceries["debit_amount"]) == Decimal("100")
    assert Decimal(zar_groceries["credit_amount"]) == Decimal("25")
    assert Decimal(zar_groceries["net_amount"]) == Decimal("-75")
    assert Decimal(buckets[("Groceries", "USD")]["net_amount"]) == Decimal("-10")
    assert body["freshness"]["as_of"] is not None
    assert body["freshness"]["data_from"] is not None
    assert body["freshness"]["data_to"] is not None
    assert body["freshness"]["is_stale"] is False
    assert body["freshness"]["threshold_seconds"] == 900


def test_summary_reuses_transaction_filters(client: TestClient, transaction_factory) -> None:
    transaction_factory(customer_id="customer-a", source="core-banking")
    transaction_factory(customer_id="customer-a", source="card-platform")
    transaction_factory(customer_id="customer-b", source="card-platform")

    response = client.get(
        "/api/v1/transactions/summary",
        params={"group_by": "source", "customer_id": "customer-a"},
    )

    assert response.status_code == 200
    buckets = response.json()["buckets"]
    assert {(item["group"], item["transaction_count"]) for item in buckets} == {
        ("card-platform", 1),
        ("core-banking", 1),
    }


def test_category_statistics_are_ranked_and_filterable(
    client: TestClient, transaction_factory
) -> None:
    transaction_factory(
        category="Travel", posted_at=datetime(2026, 7, 10, tzinfo=UTC)
    )
    transaction_factory(
        category="Travel", posted_at=datetime(2026, 7, 12, tzinfo=UTC)
    )
    transaction_factory(
        category="Groceries", posted_at=datetime(2026, 7, 11, tzinfo=UTC)
    )
    transaction_factory(category="Ignored", customer_id="another-customer")

    response = client.get(
        "/api/v1/transactions/categories", params={"customer_id": "customer-1"}
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["name"] for item in items] == ["Travel", "Groceries"]
    assert items[0]["transaction_count"] == 2
    assert items[0]["last_transaction_at"] == "2026-07-12T00:00:00Z"


def test_empty_summary_and_categories_are_stable(client: TestClient) -> None:
    summary = client.get("/api/v1/transactions/summary")
    categories = client.get("/api/v1/transactions/categories")

    assert summary.status_code == 200
    assert summary.json() == {
        "group_by": "category",
        "buckets": [],
        "freshness": {
            "as_of": None,
            "data_from": None,
            "data_to": None,
            "is_stale": True,
            "threshold_seconds": 900,
        },
    }
    assert categories.status_code == 200
    assert categories.json() == {
        "items": [],
        "freshness": {
            "as_of": None,
            "data_from": None,
            "data_to": None,
            "is_stale": True,
            "threshold_seconds": 900,
        },
    }


def test_projection_watermark_drives_stale_status(
    app, client: TestClient, transaction_factory
) -> None:
    transaction_factory()
    projected_at = datetime(2026, 7, 20, 1, 0, tzinfo=UTC)
    with app.state.database.session_factory.begin() as session:
        session.add(
            ProjectionStatus(
                name="transactions",
                projected_at=projected_at,
                data_from=None,
                data_to=None,
                source_version="delta-version-42",
            )
        )

    response = client.get("/api/v1/transactions/summary")

    assert response.status_code == 200
    freshness = response.json()["freshness"]
    assert freshness["as_of"] == "2026-07-20T01:00:00Z"
    assert freshness["is_stale"] is True


def test_successfully_projected_empty_dataset_is_fresh(app, client: TestClient) -> None:
    projected_at = datetime.now(UTC)
    with app.state.database.session_factory.begin() as session:
        session.add(
            ProjectionStatus(
                name="transactions",
                projected_at=projected_at,
                data_from=None,
                data_to=None,
                source_version="delta-version-empty",
            )
        )

    response = client.get("/api/v1/transactions/summary")

    assert response.status_code == 200
    freshness = response.json()["freshness"]
    assert freshness["as_of"] is not None
    assert freshness["data_from"] is None
    assert freshness["data_to"] is None
    assert freshness["is_stale"] is False
