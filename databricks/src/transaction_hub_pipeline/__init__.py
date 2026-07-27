"""Pure transaction-domain primitives shared by ingestion tests and tooling."""

from .categorization import Categorization, categorize
from .deduplication import DeduplicationResult, Duplicate, deduplicate
from .models import (
    CanonicalTransaction,
    Direction,
    SourceSystem,
    TransactionCategory,
    TransactionValidationError,
)
from .normalization import normalize_transaction

__all__ = [
    "CanonicalTransaction",
    "Categorization",
    "DeduplicationResult",
    "Direction",
    "Duplicate",
    "SourceSystem",
    "TransactionCategory",
    "TransactionValidationError",
    "categorize",
    "deduplicate",
    "normalize_transaction",
]
