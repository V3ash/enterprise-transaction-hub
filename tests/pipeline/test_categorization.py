from __future__ import annotations

import pytest

from transaction_hub_pipeline import Direction, TransactionCategory, categorize


@pytest.mark.parametrize(
    ("description", "merchant", "mcc", "direction", "expected", "rule"),
    [
        (
            "July payroll",
            None,
            None,
            Direction.CREDIT,
            TransactionCategory.INCOME,
            "income.salary",
        ),
        (
            "July payroll",
            None,
            None,
            Direction.DEBIT,
            TransactionCategory.OTHER,
            "fallback.other",
        ),
        (
            "Card purchase",
            "Local Bistro",
            "5812",
            Direction.DEBIT,
            TransactionCategory.DINING,
            "dining.mcc",
        ),
        (
            "Monthly service fee",
            None,
            None,
            Direction.DEBIT,
            TransactionCategory.FEES,
            "fees.bank",
        ),
        (
            "Unrecognized purchase",
            "Some Shop",
            None,
            Direction.DEBIT,
            TransactionCategory.OTHER,
            "fallback.other",
        ),
    ],
)
def test_rules_are_deterministic_and_explainable(
    description: str,
    merchant: str | None,
    mcc: str | None,
    direction: Direction,
    expected: TransactionCategory,
    rule: str,
) -> None:
    result = categorize(
        description=description,
        merchant_name=merchant,
        merchant_category_code=mcc,
        direction=direction,
    )

    assert result.category is expected
    assert result.rule_id == rule
    assert result.rule_version
