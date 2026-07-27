from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from .models import ProjectionStatus, Transaction
from .schemas import (
    CategorySummary,
    FreshnessMetadata,
    PageMetadata,
    SortOrder,
    SummaryBucket,
    SummaryGroupBy,
    TransactionDirection,
    TransactionPage,
    TransactionRead,
    TransactionSortField,
    TransactionSummary,
)


@dataclass(frozen=True, slots=True)
class TransactionFilters:
    customer_id: str | None = None
    customer_ids: frozenset[str] | None = None
    category: str | None = None
    source: str | None = None
    currency: str | None = None
    direction: TransactionDirection | None = None
    posted_from: datetime | None = None
    posted_to: datetime | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None


def _conditions(filters: TransactionFilters) -> list[object]:
    conditions: list[object] = []
    if filters.customer_id is not None:
        conditions.append(Transaction.customer_id == filters.customer_id)
    if filters.customer_ids is not None:
        conditions.append(Transaction.customer_id.in_(sorted(filters.customer_ids)))
    if filters.category is not None:
        conditions.append(Transaction.category == filters.category)
    if filters.source is not None:
        conditions.append(Transaction.source == filters.source)
    if filters.currency is not None:
        conditions.append(Transaction.currency == filters.currency)
    if filters.direction is not None:
        conditions.append(Transaction.direction == filters.direction.value)
    if filters.posted_from is not None:
        conditions.append(Transaction.posted_at >= filters.posted_from)
    if filters.posted_to is not None:
        conditions.append(Transaction.posted_at <= filters.posted_to)
    if filters.min_amount is not None:
        conditions.append(Transaction.amount >= filters.min_amount)
    if filters.max_amount is not None:
        conditions.append(Transaction.amount <= filters.max_amount)
    return conditions


class TransactionRepository:
    def __init__(self, session: Session, *, freshness_threshold_seconds: int = 900) -> None:
        self.session = session
        self.freshness_threshold_seconds = freshness_threshold_seconds

    def get(self, transaction_id: str) -> Transaction | None:
        return self.session.get(Transaction, transaction_id)

    def list(
        self,
        filters: TransactionFilters,
        *,
        page: int,
        page_size: int,
        sort_by: TransactionSortField,
        sort_order: SortOrder,
    ) -> TransactionPage:
        conditions = _conditions(filters)
        total = self.session.scalar(
            select(func.count()).select_from(Transaction).where(*conditions)
        ) or 0

        sort_columns = {
            TransactionSortField.POSTED_AT: Transaction.posted_at,
            TransactionSortField.AMOUNT: Transaction.amount,
            TransactionSortField.CATEGORY: Transaction.category,
        }
        sort_column = sort_columns[sort_by]
        ordered = sort_column.asc() if sort_order == SortOrder.ASC else sort_column.desc()
        statement: Select[tuple[Transaction]] = (
            select(Transaction)
            .where(*conditions)
            .order_by(ordered, Transaction.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        records = self.session.scalars(statement).all()

        return TransactionPage(
            items=[TransactionRead.model_validate(record) for record in records],
            pagination=PageMetadata(
                page=page,
                page_size=page_size,
                total_items=total,
                total_pages=math.ceil(total / page_size) if total else 0,
            ),
        )

    def summarize(
        self, filters: TransactionFilters, *, group_by: SummaryGroupBy
    ) -> TransactionSummary:
        conditions = _conditions(filters)
        group_columns = {
            SummaryGroupBy.CATEGORY: Transaction.category,
            SummaryGroupBy.SOURCE: Transaction.source,
            SummaryGroupBy.CURRENCY: Transaction.currency,
        }
        group_column = group_columns[group_by]
        debit_amount = func.coalesce(
            func.sum(
                case(
                    (Transaction.direction == TransactionDirection.DEBIT.value, Transaction.amount),
                    else_=Decimal("0"),
                )
            ),
            Decimal("0"),
        )
        credit_amount = func.coalesce(
            func.sum(
                case(
                    (
                        Transaction.direction == TransactionDirection.CREDIT.value,
                        Transaction.amount,
                    ),
                    else_=Decimal("0"),
                )
            ),
            Decimal("0"),
        )

        statement = select(
            group_column.label("group_value"),
            Transaction.currency.label("currency"),
            func.count(Transaction.id).label("transaction_count"),
            debit_amount.label("debit_amount"),
            credit_amount.label("credit_amount"),
        ).where(*conditions)

        if group_by == SummaryGroupBy.CURRENCY:
            statement = statement.group_by(Transaction.currency)
        else:
            statement = statement.group_by(group_column, Transaction.currency)

        rows = self.session.execute(
            statement.order_by(group_column.asc(), Transaction.currency.asc())
        ).all()
        buckets = [
            SummaryBucket(
                group=str(row.group_value),
                currency=row.currency,
                transaction_count=row.transaction_count,
                debit_amount=row.debit_amount,
                credit_amount=row.credit_amount,
                net_amount=row.credit_amount - row.debit_amount,
            )
            for row in rows
        ]
        return TransactionSummary(
            group_by=group_by,
            buckets=buckets,
            freshness=self.freshness(filters),
        )

    def freshness(self, filters: TransactionFilters) -> FreshnessMetadata:
        row = self.session.execute(
            select(
                func.max(Transaction.created_at).label("latest_created_at"),
                func.min(Transaction.posted_at).label("data_from"),
                func.max(Transaction.posted_at).label("data_to"),
            ).where(*_conditions(filters))
        ).one()
        projection_status = self.session.get(ProjectionStatus, "transactions")
        as_of = (
            projection_status.projected_at
            if projection_status is not None
            else row.latest_created_at
        )
        stale_before = datetime.now(UTC) - timedelta(
            seconds=self.freshness_threshold_seconds
        )
        return FreshnessMetadata(
            as_of=as_of,
            data_from=row.data_from,
            data_to=row.data_to,
            is_stale=as_of is None or as_of < stale_before,
            threshold_seconds=self.freshness_threshold_seconds,
        )

    def categories(self, filters: TransactionFilters) -> list[CategorySummary]:
        statement = (
            select(
                Transaction.category,
                func.count(Transaction.id).label("transaction_count"),
                func.max(Transaction.posted_at).label("last_transaction_at"),
            )
            .where(*_conditions(filters))
            .group_by(Transaction.category)
            .order_by(func.count(Transaction.id).desc(), Transaction.category.asc())
        )
        return [
            CategorySummary(
                name=row.category,
                transaction_count=row.transaction_count,
                last_transaction_at=row.last_transaction_at,
            )
            for row in self.session.execute(statement).all()
        ]
