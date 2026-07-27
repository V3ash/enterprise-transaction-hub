from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from transaction_query_api.api import build_filters
from transaction_query_api.errors import InvalidFilter
from transaction_query_api.models import UTCDateTime

pytestmark = pytest.mark.unit


class SQLiteDialect:
    name = "sqlite"


def test_utc_datetime_normalizes_aware_values_for_sqlite() -> None:
    column_type = UTCDateTime()
    south_african_time = datetime(
        2026, 7, 20, 9, 30, tzinfo=timezone(timedelta(hours=2))
    )

    stored = column_type.process_bind_param(south_african_time, SQLiteDialect())
    restored = column_type.process_result_value(stored, SQLiteDialect())

    assert stored == datetime(2026, 7, 20, 7, 30)
    assert restored == datetime(2026, 7, 20, 7, 30, tzinfo=UTC)


def test_utc_datetime_rejects_ambiguous_values() -> None:
    with pytest.raises(ValueError, match="must include a timezone"):
        UTCDateTime().process_bind_param(datetime(2026, 7, 20, 7, 30), SQLiteDialect())


def test_filter_factory_normalizes_currency() -> None:
    filters = build_filters(
        customer_id="customer-1",
        category=None,
        source=None,
        currency="zar",
        direction=None,
        posted_from=None,
        posted_to=None,
        min_amount=Decimal("10"),
        max_amount=Decimal("20"),
    )

    assert filters.currency == "ZAR"
    assert filters.min_amount == Decimal("10")


def test_filter_factory_rejects_inverted_amount_range() -> None:
    with pytest.raises(InvalidFilter) as error:
        build_filters(
            customer_id=None,
            category=None,
            source=None,
            currency=None,
            direction=None,
            posted_from=None,
            posted_to=None,
            min_amount=Decimal("20"),
            max_amount=Decimal("10"),
        )

    assert error.value.code == "invalid_filter"
    assert error.value.details[0]["field"] == "min_amount"
