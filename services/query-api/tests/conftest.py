from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from transaction_query_api.config import Settings
from transaction_query_api.main import create_app
from transaction_query_api.models import Transaction


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    database_file = tmp_path / "query-api-test.db"
    return create_app(
        Settings(
            environment="test",
            database_url=f"sqlite:///{database_file.as_posix()}",
            auto_create_schema=True,
            seed_demo_data=False,
            max_page_size=50,
            docs_enabled=True,
        )
    )


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def transaction_factory(
    app: FastAPI, client: TestClient
) -> Callable[..., Transaction]:
    sequence = itertools.count(1)

    def create_transaction(**overrides: object) -> Transaction:
        item_number = next(sequence)
        values: dict[str, object] = {
            "customer_id": "customer-1",
            "source": "core-banking",
            "source_transaction_id": f"source-{item_number}",
            "posted_at": datetime(2026, 7, item_number, 8, 30, tzinfo=UTC),
            "description": f"Transaction {item_number}",
            "merchant": "Example Merchant",
            "amount": Decimal("100.00"),
            "currency": "ZAR",
            "category": "Groceries",
            "direction": "debit",
            "ingestion_batch_id": "batch-test",
        }
        values.update(overrides)
        transaction = Transaction(**values)
        with app.state.database.session_factory.begin() as session:
            session.add(transaction)
            session.flush()
        return transaction

    return create_transaction

