"""Adapters from mock upstream contracts to the canonical transaction model."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Any
import uuid

from .categorization import categorize
from .models import (
    CanonicalTransaction,
    Direction,
    SourceSystem,
    TransactionValidationError,
)


def _required(payload: Mapping[str, Any], key: str) -> Any:
    value = payload.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise TransactionValidationError([f"{key} is required"])
    return value


def _text(value: Any, field: str) -> str:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise TransactionValidationError([f"{field} must be text"])
    result = str(value).strip()
    if not result:
        raise TransactionValidationError([f"{field} is required"])
    return result


def _optional_text(value: Any, field: str) -> str | None:
    if value is None or value == "":
        return None
    return _text(value, field)


def _datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise TransactionValidationError([f"{field} must be an ISO-8601 timestamp"])
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise TransactionValidationError(
            [f"{field} must be an ISO-8601 timestamp"]
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TransactionValidationError([f"{field} must include a timezone"])
    return parsed.astimezone(timezone.utc)


def _optional_datetime(value: Any, field: str) -> datetime | None:
    return None if value is None or value == "" else _datetime(value, field)


def _decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise TransactionValidationError([f"{field} must be a decimal number"])
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise TransactionValidationError([f"{field} must be a decimal number"]) from exc
    if not parsed.is_finite() or parsed == 0:
        raise TransactionValidationError([f"{field} must be finite and non-zero"])
    return parsed


def _currency(value: Any) -> str:
    currency = _text(value, "currency").upper()
    if len(currency) != 3 or not currency.isalpha() or not currency.isascii():
        raise TransactionValidationError(["currency must be a three-letter ISO code"])
    return currency


def _direction(value: Any, *, amount: Decimal | None = None) -> Direction:
    if value is None and amount is not None:
        return Direction.DEBIT if amount < 0 else Direction.CREDIT
    normalized = str(value).strip().upper()
    aliases = {
        "DEBIT": Direction.DEBIT,
        "DBIT": Direction.DEBIT,
        "D": Direction.DEBIT,
        "CREDIT": Direction.CREDIT,
        "CRDT": Direction.CREDIT,
        "C": Direction.CREDIT,
    }
    if normalized not in aliases:
        raise TransactionValidationError(["direction is not recognized"])
    return aliases[normalized]


def _payload_hash(payload: Mapping[str, Any]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _canonical_id(source: SourceSystem, source_transaction_id: str) -> str:
    material = f"transaction-hub-v1|{source.value}|{source_transaction_id}"
    # RFC 9562 UUIDv8: the SHA-256 digest provides deterministic custom bits,
    # while explicit version/variant bits keep the identifier UUID-compatible.
    digest = list(hashlib.sha256(material.encode("utf-8")).hexdigest()[:32])
    digest[12] = "8"
    digest[16] = "a"
    return str(uuid.UUID(hex="".join(digest)))


def _source_a(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize the JSON contract exposed by mock source A."""

    amount_object = _required(payload, "amount")
    if not isinstance(amount_object, Mapping):
        raise TransactionValidationError(["amount must be an object"])
    signed_amount = _decimal(_required(amount_object, "value"), "amount.value")
    merchant = payload.get("merchant") or {}
    if not isinstance(merchant, Mapping):
        raise TransactionValidationError(["merchant must be an object"])
    return {
        "source_transaction_id": _text(
            _required(payload, "transaction_id"), "transaction_id"
        ),
        "customer_id": _text(_required(payload, "customer_id"), "customer_id"),
        "account_id": _text(_required(payload, "account_id"), "account_id"),
        "occurred_at": _datetime(_required(payload, "booked_at"), "booked_at"),
        "posted_at": _optional_datetime(payload.get("posted_at"), "posted_at"),
        "amount": abs(signed_amount),
        "currency": _currency(_required(amount_object, "currency")),
        "direction": _direction(_required(payload, "direction"), amount=signed_amount),
        "description": _text(_required(payload, "description"), "description"),
        "merchant_name": _optional_text(merchant.get("name"), "merchant.name"),
        "merchant_category_code": _optional_text(merchant.get("mcc"), "merchant.mcc"),
    }


def _source_b(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize the flat CSV row contract exposed by mock source B."""

    signed_amount = _decimal(_required(payload, "signed_amount"), "signed_amount")
    return {
        "source_transaction_id": _text(_required(payload, "id"), "id"),
        "customer_id": _text(_required(payload, "customer_id"), "customer_id"),
        "account_id": _text(_required(payload, "account_ref"), "account_ref"),
        "occurred_at": _datetime(_required(payload, "timestamp"), "timestamp"),
        "posted_at": _optional_datetime(payload.get("posted_at"), "posted_at"),
        "amount": abs(signed_amount),
        "currency": _currency(_required(payload, "currency")),
        "direction": _direction(payload.get("direction"), amount=signed_amount),
        "description": _text(
            payload.get("narrative")
            or payload.get("counterparty")
            or "Imported transaction",
            "narrative",
        ),
        "merchant_name": _optional_text(payload.get("counterparty"), "counterparty"),
        "merchant_category_code": _optional_text(
            payload.get("merchant_category_code"), "merchant_category_code"
        ),
    }


def _core_banking(payload: Mapping[str, Any]) -> dict[str, Any]:
    amount_object = _required(payload, "amount")
    if not isinstance(amount_object, Mapping):
        raise TransactionValidationError(["amount must be an object"])
    signed_amount = _decimal(_required(amount_object, "value"), "amount.value")
    merchant = payload.get("merchant") or {}
    if not isinstance(merchant, Mapping):
        raise TransactionValidationError(["merchant must be an object"])
    return {
        "source_transaction_id": _text(
            _required(payload, "transactionId"), "transactionId"
        ),
        "customer_id": _text(_required(payload, "customerId"), "customerId"),
        "account_id": _text(_required(payload, "accountId"), "accountId"),
        "occurred_at": _datetime(_required(payload, "bookingDate"), "bookingDate"),
        "posted_at": _optional_datetime(payload.get("valueDate"), "valueDate"),
        "amount": abs(signed_amount),
        "currency": _currency(_required(amount_object, "currency")),
        "direction": _direction(payload.get("direction"), amount=signed_amount),
        "description": _text(_required(payload, "description"), "description"),
        "merchant_name": _optional_text(merchant.get("name"), "merchant.name"),
        "merchant_category_code": _optional_text(merchant.get("mcc"), "merchant.mcc"),
    }


def _card_processor(payload: Mapping[str, Any]) -> dict[str, Any]:
    merchant = payload.get("merchant") or {}
    if not isinstance(merchant, Mapping):
        raise TransactionValidationError(["merchant must be an object"])
    amount = _decimal(_required(payload, "billing_amount"), "billing_amount")
    return {
        "source_transaction_id": _text(_required(payload, "id"), "id"),
        "customer_id": _text(_required(payload, "customer_id"), "customer_id"),
        "account_id": _text(_required(payload, "card_account_id"), "card_account_id"),
        "occurred_at": _datetime(_required(payload, "authorized_at"), "authorized_at"),
        "posted_at": _optional_datetime(payload.get("posted_at"), "posted_at"),
        "amount": abs(amount),
        "currency": _currency(_required(payload, "billing_currency")),
        "direction": _direction(payload.get("direction", "DEBIT"), amount=amount),
        "description": _text(
            payload.get("description") or merchant.get("name") or "Card transaction",
            "description",
        ),
        "merchant_name": _optional_text(merchant.get("name"), "merchant.name"),
        "merchant_category_code": _optional_text(merchant.get("mcc"), "merchant.mcc"),
    }


def _open_banking(payload: Mapping[str, Any]) -> dict[str, Any]:
    amount = _decimal(_required(payload, "amount"), "amount")
    return {
        "source_transaction_id": _text(
            _required(payload, "transaction_id"), "transaction_id"
        ),
        "customer_id": _text(_required(payload, "customer_id"), "customer_id"),
        "account_id": _text(_required(payload, "account_id"), "account_id"),
        "occurred_at": _datetime(
            _required(payload, "booking_datetime"), "booking_datetime"
        ),
        "posted_at": _optional_datetime(
            payload.get("value_datetime"), "value_datetime"
        ),
        "amount": abs(amount),
        "currency": _currency(_required(payload, "currency")),
        "direction": _direction(
            _required(payload, "credit_debit_indicator"), amount=amount
        ),
        "description": _text(
            _required(payload, "remittance_information"), "remittance_information"
        ),
        "merchant_name": _optional_text(payload.get("merchant_name"), "merchant_name"),
        "merchant_category_code": _optional_text(
            payload.get("merchant_category_code"), "merchant_category_code"
        ),
    }


_ADAPTERS = {
    SourceSystem.SOURCE_A: _source_a,
    SourceSystem.SOURCE_B: _source_b,
    SourceSystem.CORE_BANKING: _core_banking,
    SourceSystem.CARD_PROCESSOR: _card_processor,
    SourceSystem.OPEN_BANKING: _open_banking,
}


def normalize_transaction(
    source_system: SourceSystem | str,
    payload: Mapping[str, Any],
    *,
    ingested_at: datetime | None = None,
    source_file: str | None = None,
) -> CanonicalTransaction:
    """Normalize one event or raise a field-oriented validation error."""

    try:
        source = SourceSystem(source_system)
    except ValueError as exc:
        raise TransactionValidationError(
            [f"unsupported source system: {source_system}"]
        ) from exc
    if not isinstance(payload, Mapping):
        raise TransactionValidationError(["payload must be an object"])

    values = _ADAPTERS[source](payload)
    classification = categorize(
        description=values["description"],
        merchant_name=values["merchant_name"],
        merchant_category_code=values["merchant_category_code"],
        direction=values["direction"],
    )
    received_at = ingested_at or datetime.now(timezone.utc)
    return CanonicalTransaction(
        transaction_id=_canonical_id(source, values["source_transaction_id"]),
        source_system=source,
        category=classification.category,
        category_rule_id=classification.rule_id,
        category_rule_version=classification.rule_version,
        source_payload_hash=_payload_hash(payload),
        ingested_at=received_at,
        source_file=source_file,
        **values,
    )
