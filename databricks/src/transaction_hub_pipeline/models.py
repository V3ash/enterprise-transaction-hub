"""Canonical transaction model with strict, dependency-free validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
import re
import uuid


_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


class TransactionValidationError(ValueError):
    """Raised when a source event cannot form a safe canonical transaction."""

    def __init__(self, issues: list[str] | tuple[str, ...]):
        self.issues = tuple(issues)
        super().__init__("; ".join(self.issues))


class SourceSystem(StrEnum):
    SOURCE_A = "source_a"
    SOURCE_B = "source_b"
    CORE_BANKING = "core_banking"
    CARD_PROCESSOR = "card_processor"
    OPEN_BANKING = "open_banking"


class Direction(StrEnum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


class TransactionCategory(StrEnum):
    GROCERIES = "GROCERIES"
    DINING = "DINING"
    TRANSPORT = "TRANSPORT"
    UTILITIES = "UTILITIES"
    HOUSING = "HOUSING"
    ENTERTAINMENT = "ENTERTAINMENT"
    HEALTHCARE = "HEALTHCARE"
    TRAVEL = "TRAVEL"
    TRANSFER = "TRANSFER"
    INCOME = "INCOME"
    CASH = "CASH"
    FEES = "FEES"
    OTHER = "OTHER"


@dataclass(frozen=True, slots=True)
class CanonicalTransaction:
    """Normalized transaction used at the Silver boundary.

    ``amount`` is always positive; ``direction`` carries the sign. Timestamps must
    be timezone-aware so that source-local timestamps cannot silently shift dates.
    """

    transaction_id: str
    source_system: SourceSystem
    source_transaction_id: str
    customer_id: str
    account_id: str
    occurred_at: datetime
    posted_at: datetime | None
    amount: Decimal
    currency: str
    direction: Direction
    description: str
    merchant_name: str | None
    merchant_category_code: str | None
    category: TransactionCategory
    category_rule_id: str
    category_rule_version: str
    source_payload_hash: str
    ingested_at: datetime
    source_file: str | None = None

    def __post_init__(self) -> None:
        issues: list[str] = []
        for field_name in (
            "transaction_id",
            "source_transaction_id",
            "customer_id",
            "account_id",
            "description",
            "category_rule_id",
            "category_rule_version",
            "source_payload_hash",
        ):
            if not str(getattr(self, field_name)).strip():
                issues.append(f"{field_name} is required")

        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            issues.append("occurred_at must include a timezone")
        if self.posted_at is not None and (
            self.posted_at.tzinfo is None or self.posted_at.utcoffset() is None
        ):
            issues.append("posted_at must include a timezone")
        if self.ingested_at.tzinfo is None or self.ingested_at.utcoffset() is None:
            issues.append("ingested_at must include a timezone")
        if not self.amount.is_finite() or self.amount <= 0:
            issues.append("amount must be finite and greater than zero")
        if not _CURRENCY_PATTERN.fullmatch(self.currency):
            issues.append("currency must be a three-letter uppercase ISO code")
        if self.merchant_category_code is not None and not re.fullmatch(
            r"\d{4}", self.merchant_category_code
        ):
            issues.append("merchant_category_code must contain four digits")
        if not re.fullmatch(r"[0-9a-f]{64}", self.source_payload_hash):
            issues.append("source_payload_hash must be a lowercase SHA-256 digest")
        try:
            uuid.UUID(self.transaction_id)
        except (AttributeError, TypeError, ValueError):
            issues.append("transaction_id must be a UUID")
        if len(self.source_transaction_id) > 128:
            issues.append("source_transaction_id must not exceed 128 characters")
        if len(self.customer_id) > 64:
            issues.append("customer_id must not exceed 64 characters")
        if len(self.description) > 512:
            issues.append("description must not exceed 512 characters")
        if self.merchant_name is not None and len(self.merchant_name) > 256:
            issues.append("merchant_name must not exceed 256 characters")

        if issues:
            raise TransactionValidationError(issues)

    @property
    def signed_amount(self) -> Decimal:
        """Return the accounting sign while retaining an unsigned stored amount."""

        return -self.amount if self.direction is Direction.DEBIT else self.amount
