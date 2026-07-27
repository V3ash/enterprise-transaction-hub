"""Deterministic, explainable categorization rules for canonical transactions."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .models import Direction, TransactionCategory


RULE_VERSION = "2026.07.1"


@dataclass(frozen=True, slots=True)
class Categorization:
    category: TransactionCategory
    rule_id: str
    rule_version: str = RULE_VERSION


@dataclass(frozen=True, slots=True)
class _Rule:
    rule_id: str
    category: TransactionCategory
    keywords: frozenset[str] = frozenset()
    mccs: frozenset[str] = frozenset()
    direction: Direction | None = None


# Rules are intentionally ordered. Specific signals precede broad text matches so
# that every classification can be explained by one stable rule identifier.
_RULES = (
    _Rule(
        "income.salary",
        TransactionCategory.INCOME,
        frozenset({"salary", "payroll", "wages", "bonus"}),
        direction=Direction.CREDIT,
    ),
    _Rule(
        "fees.bank",
        TransactionCategory.FEES,
        frozenset({"service fee", "bank fee", "monthly fee", "overdraft fee"}),
    ),
    _Rule(
        "cash.atm",
        TransactionCategory.CASH,
        frozenset({"atm", "cash withdrawal", "cash deposit"}),
        frozenset({"6010", "6011"}),
    ),
    _Rule(
        "transfer.account",
        TransactionCategory.TRANSFER,
        frozenset({"transfer", "eft", "instant payment", "payment to"}),
    ),
    _Rule(
        "groceries.mcc",
        TransactionCategory.GROCERIES,
        frozenset(
            {"grocery", "supermarket", "checkers", "pick n pay", "woolworths food"}
        ),
        frozenset({"5411", "5422", "5441", "5451", "5462", "5499"}),
    ),
    _Rule(
        "dining.mcc",
        TransactionCategory.DINING,
        frozenset({"restaurant", "cafe", "coffee", "takeaway", "uber eats"}),
        frozenset({"5812", "5813", "5814"}),
    ),
    _Rule(
        "transport.mcc",
        TransactionCategory.TRANSPORT,
        frozenset({"uber", "bolt", "fuel", "petrol", "parking", "toll"}),
        frozenset({"4111", "4121", "4784", "5541", "5542"}),
    ),
    _Rule(
        "utilities.recurring",
        TransactionCategory.UTILITIES,
        frozenset({"electricity", "water bill", "municipality", "internet", "mobile"}),
        frozenset({"4814", "4899", "4900"}),
    ),
    _Rule(
        "housing.recurring",
        TransactionCategory.HOUSING,
        frozenset({"rent", "mortgage", "home loan", "body corporate"}),
    ),
    _Rule(
        "healthcare.mcc",
        TransactionCategory.HEALTHCARE,
        frozenset({"pharmacy", "doctor", "clinic", "hospital", "medical"}),
        frozenset({"5912", "8011", "8021", "8062"}),
    ),
    _Rule(
        "travel.mcc",
        TransactionCategory.TRAVEL,
        frozenset({"airline", "flight", "hotel", "airways"}),
        frozenset({"3000", "4511", "7011"}),
    ),
    _Rule(
        "entertainment.mcc",
        TransactionCategory.ENTERTAINMENT,
        frozenset({"netflix", "spotify", "cinema", "gaming", "theatre"}),
        frozenset({"5735", "5815", "7832", "7922"}),
    ),
)


def _searchable_text(*parts: str | None) -> str:
    return " ".join(
        re.sub(r"[^a-z0-9]+", " ", part.lower()).strip() for part in parts if part
    )


def _contains_keyword(text: str, keyword: str) -> bool:
    return re.search(rf"(?:^|\s){re.escape(keyword)}(?:$|\s)", text) is not None


def categorize(
    *,
    description: str,
    merchant_name: str | None = None,
    merchant_category_code: str | None = None,
    direction: Direction,
) -> Categorization:
    """Categorize a transaction with an auditable first-match-wins ruleset."""

    text = _searchable_text(description, merchant_name)
    for rule in _RULES:
        if rule.direction is not None and rule.direction is not direction:
            continue
        if merchant_category_code and merchant_category_code in rule.mccs:
            return Categorization(rule.category, rule.rule_id)
        if any(_contains_keyword(text, keyword) for keyword in rule.keywords):
            return Categorization(rule.category, rule.rule_id)
    return Categorization(TransactionCategory.OTHER, "fallback.other")
