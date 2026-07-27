from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TransactionDirection(StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"


class TransactionSortField(StrEnum):
    POSTED_AT = "posted_at"
    AMOUNT = "amount"
    CATEGORY = "category"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class SummaryGroupBy(StrEnum):
    CATEGORY = "category"
    SOURCE = "source"
    CURRENCY = "currency"


class ErrorDetail(BaseModel):
    field: str | None = None
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    correlation_id: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class TransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    source: str
    source_transaction_id: str
    posted_at: datetime
    description: str
    merchant: str | None
    amount: Decimal
    currency: str
    category: str
    direction: TransactionDirection
    ingestion_batch_id: str | None


class PageMetadata(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class TransactionPage(BaseModel):
    items: list[TransactionRead]
    pagination: PageMetadata


class SummaryBucket(BaseModel):
    group: str
    currency: str
    transaction_count: int
    debit_amount: Decimal
    credit_amount: Decimal
    net_amount: Decimal


class FreshnessMetadata(BaseModel):
    as_of: datetime | None
    data_from: datetime | None
    data_to: datetime | None
    is_stale: bool
    threshold_seconds: int


class TransactionSummary(BaseModel):
    group_by: SummaryGroupBy
    buckets: list[SummaryBucket]
    freshness: FreshnessMetadata


class CategorySummary(BaseModel):
    name: str
    transaction_count: int
    last_transaction_at: datetime


class CategoryList(BaseModel):
    items: list[CategorySummary]
    freshness: FreshnessMetadata


class RootResponse(BaseModel):
    service: str
    version: str
    documentation: str | None


class AuthContext(BaseModel):
    subject: str
    tenant_id: str | None
    display_name: str | None
    scopes: list[str]
    roles: list[str]
    customer_ids: list[str]
    unrestricted_customer_access: bool
    auth_mode: str
