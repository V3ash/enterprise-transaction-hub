from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config

pytestmark = pytest.mark.integration


def test_initial_migration_upgrades_and_downgrades_clean_database(
    tmp_path: Path, monkeypatch
) -> None:
    service_root = Path(__file__).resolve().parents[1]
    database_file = tmp_path / "migration-test.db"
    database_url = f"sqlite:///{database_file.as_posix()}"
    monkeypatch.setenv("QUERY_API_DATABASE_URL", database_url)
    monkeypatch.setenv("QUERY_API_ENVIRONMENT", "test")

    config = Config(str(service_root / "alembic.ini"))
    command.upgrade(config, "head")

    engine = sa.create_engine(database_url)
    inspector = sa.inspect(engine)
    assert "transactions" in inspector.get_table_names()
    assert "projection_status" in inspector.get_table_names()
    assert {column["name"] for column in inspector.get_columns("transactions")} == {
        "id",
        "customer_id",
        "source",
        "source_transaction_id",
        "posted_at",
        "description",
        "merchant",
        "amount",
        "currency",
        "category",
        "direction",
        "ingestion_batch_id",
        "created_at",
    }
    assert {
        "ix_transactions_category",
        "ix_transactions_category_posted",
        "ix_transactions_customer_id",
        "ix_transactions_customer_posted",
        "ix_transactions_posted_at",
    }.issubset({index["name"] for index in inspector.get_indexes("transactions")})
    engine.dispose()

    command.downgrade(config, "base")
    engine = sa.create_engine(database_url)
    assert "transactions" not in sa.inspect(engine).get_table_names()
    assert "projection_status" not in sa.inspect(engine).get_table_names()
    engine.dispose()
