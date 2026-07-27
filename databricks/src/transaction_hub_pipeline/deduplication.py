"""Deterministic exact and cross-source semantic transaction deduplication."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
import hashlib
import re

from .models import CanonicalTransaction, SourceSystem


@dataclass(frozen=True, slots=True)
class Duplicate:
    transaction: CanonicalTransaction
    survivor_transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class DeduplicationResult:
    unique: tuple[CanonicalTransaction, ...]
    duplicates: tuple[Duplicate, ...]


_SOURCE_PRIORITY = {
    SourceSystem.SOURCE_A: 0,
    SourceSystem.SOURCE_B: 1,
    SourceSystem.CORE_BANKING: 0,
    SourceSystem.CARD_PROCESSOR: 1,
    SourceSystem.OPEN_BANKING: 2,
}


def _normalized_text(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def semantic_signature(transaction: CanonicalTransaction) -> str:
    """Hash stable business fields, deliberately excluding source identifiers."""

    merchant_or_description = _normalized_text(
        transaction.merchant_name
    ) or _normalized_text(transaction.description)
    amount = transaction.amount.quantize(Decimal("0.01"))
    material = "|".join(
        (
            transaction.customer_id,
            transaction.account_id,
            str(amount),
            transaction.currency,
            transaction.direction.value,
            merchant_or_description,
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _completeness(transaction: CanonicalTransaction) -> int:
    return sum(
        value is not None
        for value in (
            transaction.posted_at,
            transaction.merchant_name,
            transaction.merchant_category_code,
            transaction.source_file,
        )
    )


def _preference(transaction: CanonicalTransaction) -> tuple[int, int, object, str]:
    return (
        _SOURCE_PRIORITY[transaction.source_system],
        -_completeness(transaction),
        transaction.ingested_at,
        transaction.transaction_id,
    )


def deduplicate(
    transactions: list[CanonicalTransaction] | tuple[CanonicalTransaction, ...],
    *,
    semantic_tolerance: timedelta = timedelta(minutes=5),
) -> DeduplicationResult:
    """Select deterministic survivors for exact IDs and near-time semantic matches.

    Exact source IDs are always duplicates. Cross-source candidates must share
    business fields and belong to an event-time session whose consecutive gaps
    do not exceed ``semantic_tolerance``. A bounded session gap avoids collapsing
    unrelated recurring transactions while matching Spark ``session_window``.
    """

    if semantic_tolerance < timedelta(0):
        raise ValueError("semantic_tolerance must not be negative")

    exact_groups: dict[tuple[SourceSystem, str], list[CanonicalTransaction]] = (
        defaultdict(list)
    )
    for transaction in transactions:
        exact_groups[
            (transaction.source_system, transaction.source_transaction_id)
        ].append(transaction)

    exact_survivors: list[CanonicalTransaction] = []
    duplicates: list[Duplicate] = []
    for group in exact_groups.values():
        ordered = sorted(group, key=_preference)
        winner = ordered[0]
        exact_survivors.append(winner)
        duplicates.extend(
            Duplicate(candidate, winner.transaction_id, "exact_source_id")
            for candidate in ordered[1:]
        )

    semantic_groups: dict[str, list[CanonicalTransaction]] = defaultdict(list)
    for transaction in exact_survivors:
        semantic_groups[semantic_signature(transaction)].append(transaction)

    survivors: list[CanonicalTransaction] = []
    for group in semantic_groups.values():
        chronological = sorted(
            group, key=lambda item: (item.occurred_at, item.transaction_id)
        )
        sessions: list[list[CanonicalTransaction]] = []
        for transaction in chronological:
            if (
                not sessions
                or transaction.occurred_at - sessions[-1][-1].occurred_at
                > semantic_tolerance
            ):
                sessions.append([transaction])
            else:
                sessions[-1].append(transaction)
        for session in sessions:
            winner = min(session, key=_preference)
            survivors.append(winner)
            duplicates.extend(
                Duplicate(candidate, winner.transaction_id, "semantic_fingerprint")
                for candidate in session
                if candidate is not winner
            )

    survivors.sort(key=lambda item: (item.occurred_at, item.transaction_id))
    duplicates.sort(
        key=lambda item: (item.transaction.occurred_at, item.transaction.transaction_id)
    )
    return DeduplicationResult(tuple(survivors), tuple(duplicates))
