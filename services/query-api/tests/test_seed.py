from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from transaction_query_api.config import Settings
from transaction_query_api.main import create_app
from transaction_query_api.models import Transaction
from transaction_query_api.seed import (
    DEMO_BATCH_ID,
    LEGACY_DEMO_BATCH_ID,
    seed_demo_transactions,
)


def test_demo_seed_is_repeatable_and_represents_multiple_sources(app, client) -> None:
    with app.state.database.session_factory.begin() as session:
        assert seed_demo_transactions(session) == 10

    with app.state.database.session_factory.begin() as session:
        assert seed_demo_transactions(session) == 0
        source_counts = dict(
            session.execute(
                select(Transaction.source, func.count())
                .where(Transaction.ingestion_batch_id == DEMO_BATCH_ID)
                .group_by(Transaction.source)
            ).all()
        )
        category_count = session.scalar(
            select(func.count(func.distinct(Transaction.category))).where(
                Transaction.ingestion_batch_id == DEMO_BATCH_ID
            )
        )

    assert source_counts == {"source_a": 5, "source_b": 5}
    assert category_count is not None and category_count >= 8

    response = client.get("/api/v1/transactions/summary?group_by=source")

    assert response.status_code == 200
    assert {bucket["group"] for bucket in response.json()["buckets"]} == {
        "source_a",
        "source_b",
    }


def test_demo_seed_replaces_the_legacy_three_row_dataset(app, client) -> None:
    now = datetime.now(UTC)
    with app.state.database.session_factory.begin() as session:
        session.add_all(
            [
                Transaction(
                    id=f"10000000-0000-4000-8000-{index:012d}",
                    customer_id="customer-1001",
                    source="demo",
                    source_transaction_id=f"demo-{index:03d}",
                    posted_at=now,
                    description="Legacy demo transaction",
                    merchant=None,
                    amount=Decimal("1.00"),
                    currency="ZAR",
                    category="Legacy",
                    direction="debit",
                    ingestion_batch_id=LEGACY_DEMO_BATCH_ID,
                )
                for index in range(1, 4)
            ]
        )

    with app.state.database.session_factory.begin() as session:
        assert seed_demo_transactions(session) == 10

    with app.state.database.session_factory.begin() as session:
        assert session.scalar(select(func.count()).select_from(Transaction)) == 10
        assert (
            session.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.ingestion_batch_id == LEGACY_DEMO_BATCH_ID)
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Transaction)
                .where(Transaction.ingestion_batch_id == DEMO_BATCH_ID)
            )
            == 10
        )

    response = client.get("/api/v1/transactions?page_size=50")
    assert response.status_code == 200
    assert response.json()["pagination"]["total_items"] == 10


def test_development_demo_mode_creates_and_seeds_its_database(tmp_path: Path) -> None:
    database_file = tmp_path / "cloud-demo.db"
    app = create_app(
        Settings(
            environment="development",
            database_url=f"sqlite:///{database_file.as_posix()}",
            auto_create_schema=True,
            seed_demo_data=True,
            auth_mode="development",
        )
    )

    with TestClient(app) as client:
        transactions = client.get("/api/v1/transactions?page_size=100")
        source_summary = client.get("/api/v1/transactions/summary?group_by=source")

    assert transactions.status_code == 200
    assert transactions.json()["pagination"]["total_items"] == 10
    assert source_summary.status_code == 200
    assert {bucket["group"] for bucket in source_summary.json()["buckets"]} == {
        "source_a",
        "source_b",
    }
