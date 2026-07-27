from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .database import Database
from .models import Transaction

DEMO_BATCH_ID = "demo-batch-v2"
LEGACY_DEMO_BATCH_ID = "demo-batch-1"


def seed_demo_transactions(session: Session) -> int:
    existing = session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.ingestion_batch_id == DEMO_BATCH_ID)
    )
    if existing:
        return 0

    # The original three-row demo used the same deterministic primary keys as
    # the first three v2 records. Remove only that known synthetic batch before
    # inserting the replacement dataset so existing local PostgreSQL volumes
    # can upgrade without a duplicate-primary-key failure.
    session.execute(
        delete(Transaction).where(
            Transaction.source == "demo",
            Transaction.ingestion_batch_id == LEGACY_DEMO_BATCH_ID,
        )
    )

    now = datetime.now(UTC)
    records = [
        Transaction(
            id="10000000-0000-4000-8000-000000000001",
            customer_id="customer-1001",
            source="source_a",
            source_transaction_id="source-a-001",
            posted_at=now - timedelta(hours=4),
            description="Salary payment",
            merchant="Example Employer",
            amount=Decimal("58500.00"),
            currency="ZAR",
            category="Income",
            direction="credit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000002",
            customer_id="customer-1001",
            source="source_b",
            source_transaction_id="source-b-001",
            posted_at=now - timedelta(days=1),
            description="Cloud hosting subscription",
            merchant="Contoso Cloud",
            amount=Decimal("1299.00"),
            currency="ZAR",
            category="Technology",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000003",
            customer_id="customer-1001",
            source="source_b",
            source_transaction_id="source-b-002",
            posted_at=now - timedelta(days=2),
            description="Airport transfer",
            merchant="City Taxi",
            amount=Decimal("420.50"),
            currency="ZAR",
            category="Transport",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000004",
            customer_id="customer-1001",
            source="source_b",
            source_transaction_id="source-b-003",
            posted_at=now - timedelta(days=3),
            description="Weekly grocery shop",
            merchant="Example Market",
            amount=Decimal("865.40"),
            currency="ZAR",
            category="Groceries",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000005",
            customer_id="customer-1001",
            source="source_a",
            source_transaction_id="source-a-002",
            posted_at=now - timedelta(days=4),
            description="Electricity account payment",
            merchant="City Power",
            amount=Decimal("1745.20"),
            currency="ZAR",
            category="Utilities",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000006",
            customer_id="customer-1001",
            source="source_b",
            source_transaction_id="source-b-004",
            posted_at=now - timedelta(days=5),
            description="Client coffee meeting",
            merchant="Example Coffee",
            amount=Decimal("68.00"),
            currency="ZAR",
            category="Dining",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000007",
            customer_id="customer-1001",
            source="source_a",
            source_transaction_id="source-a-003",
            posted_at=now - timedelta(days=6),
            description="International transfer received",
            merchant="Example Overseas Client",
            amount=Decimal("250.00"),
            currency="USD",
            category="Transfers",
            direction="credit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000008",
            customer_id="customer-1002",
            source="source_a",
            source_transaction_id="source-a-004",
            posted_at=now - timedelta(hours=8),
            description="Salary payment",
            merchant="Second Example Employer",
            amount=Decimal("42000.00"),
            currency="ZAR",
            category="Income",
            direction="credit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000009",
            customer_id="customer-1002",
            source="source_b",
            source_transaction_id="source-b-005",
            posted_at=now - timedelta(days=1, hours=3),
            description="Pharmacy purchase",
            merchant="Example Pharmacy",
            amount=Decimal("312.75"),
            currency="ZAR",
            category="Health",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
        Transaction(
            id="10000000-0000-4000-8000-000000000010",
            customer_id="customer-1002",
            source="source_a",
            source_transaction_id="source-a-005",
            posted_at=now - timedelta(days=2, hours=2),
            description="Monthly rent payment",
            merchant="Example Property Management",
            amount=Decimal("12500.00"),
            currency="ZAR",
            category="Housing",
            direction="debit",
            ingestion_batch_id=DEMO_BATCH_ID,
        ),
    ]
    session.add_all(records)
    session.flush()
    return len(records)


def main() -> None:
    settings = get_settings()
    database = Database(settings.database_url)
    database.create_schema()
    with database.session_factory.begin() as session:
        inserted = seed_demo_transactions(session)
    database.dispose()
    print(f"Inserted {inserted} demo transactions.")


if __name__ == "__main__":
    main()
