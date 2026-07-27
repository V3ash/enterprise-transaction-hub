"""Load and validate a source-onboarding manifest without accepting credentials."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import KeysetCursor

_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,127}$")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_QUALIFIED_IDENTIFIER = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){0,2}$"
)
_SOURCE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
_BLOCKED_SECRET_KEYS = {
    "access_key",
    "api_key",
    "client_secret",
    "credential",
    "database_url",
    "dsn",
    "password",
    "private_key",
    "secret",
    "secret_key",
    "token",
    "connection_string",
}
_DSN_PREFIXES = (
    "postgresql://",
    "postgres://",
    "mysql://",
    "mssql://",
    "oracle://",
    "jdbc:",
)
_REQUIRED_OWNERS = ("business", "database", "data", "devops")
_REQUIRED_FIELDS = (
    "source_transaction_id",
    "customer_id",
    "account_id",
    "occurred_at",
    "amount",
    "currency",
    "direction",
    "description",
)
_OPTIONAL_FIELDS = (
    "posted_at",
    "merchant_name",
    "merchant_category_code",
    "correlation_id",
)


class ManifestError(ValueError):
    """Raised when onboarding configuration is unsafe or incomplete."""

    def __init__(self, issues: list[str] | tuple[str, ...]):
        self.issues = tuple(issues)
        super().__init__("; ".join(self.issues))


@dataclass(frozen=True, slots=True)
class SourceManifest:
    """Reviewed, environment-neutral contract for one source adapter."""

    manifest_version: int
    adapter_id: str
    source_system: str
    owners: dict[str, str]
    change_ref: str
    engine: str
    connection_env: str
    approved_object: str
    source_timezone: str
    classification: str
    extraction_mode: str
    watermark_column: str
    tie_breaker_column: str
    initial_cursor: KeysetCursor
    batch_size: int
    query_timeout_seconds: int
    delete_semantics: str
    source_schema_version: int
    canonical_schema_version: int
    event_type: str
    field_map: dict[str, str]
    raw_columns: tuple[str, ...]
    preserve_approved_raw_fields: bool
    transport: str
    landing_path_env: str
    checkpoint_path_env: str
    partition_key: str
    freshness_slo_minutes: int
    max_rejected_percent: float
    expected_max_records_per_run: int
    runbook_ref: str
    enabled: bool

    @property
    def selected_columns(self) -> tuple[str, ...]:
        """Return the reviewed column allowlist needed by extraction and mapping."""

        ordered = [
            self.watermark_column,
            self.tie_breaker_column,
            *self.raw_columns,
        ]
        return tuple(dict.fromkeys(ordered))


def _mapping(value: Any, path: str, issues: list[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        issues.append(f"{path} must be an object")
        return {}
    return value


def _reject_unknown_keys(
    value: dict[str, Any], path: str, allowed: set[str], issues: list[str]
) -> None:
    unknown = set(value).difference(allowed)
    if unknown:
        issues.append(f"{path} contains unsupported fields: {', '.join(sorted(unknown))}")


def _text(value: Any, path: str, issues: list[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        issues.append(f"{path} must be non-empty text")
        return ""
    return value.strip()


def _integer(
    value: Any,
    path: str,
    issues: list[str],
    *,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        issues.append(f"{path} must be an integer")
        return minimum
    if value < minimum or (maximum is not None and value > maximum):
        upper = f" and at most {maximum}" if maximum is not None else ""
        issues.append(f"{path} must be at least {minimum}{upper}")
    return value


def _number(
    value: Any,
    path: str,
    issues: list[str],
    *,
    minimum: float,
    maximum: float,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        issues.append(f"{path} must be numeric")
        return minimum
    result = float(value)
    if not minimum <= result <= maximum:
        issues.append(f"{path} must be between {minimum} and {maximum}")
    return result


def _utc_datetime(value: Any, path: str, issues: list[str]) -> datetime:
    if not isinstance(value, str):
        issues.append(f"{path} must be an ISO-8601 timestamp")
        return datetime(1970, 1, 1, tzinfo=UTC)
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        issues.append(f"{path} must be an ISO-8601 timestamp")
        return datetime(1970, 1, 1, tzinfo=UTC)
    if result.tzinfo is None or result.utcoffset() is None:
        issues.append(f"{path} must include a timezone")
        return result.replace(tzinfo=UTC)
    return result.astimezone(UTC)


def _validate_identifier(value: str, path: str, issues: list[str]) -> None:
    if value and not _IDENTIFIER.fullmatch(value):
        issues.append(f"{path} must be a simple SQL identifier")


def _reject_secret_material(value: Any, path: str, issues: list[str]) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            key_text = str(key)
            if key_text.lower() in _BLOCKED_SECRET_KEYS:
                issues.append(f"{path}.{key_text} must be an environment or vault reference")
            _reject_secret_material(nested, f"{path}.{key_text}", issues)
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            _reject_secret_material(nested, f"{path}[{index}]", issues)
    elif isinstance(value, str) and value.strip().lower().startswith(_DSN_PREFIXES):
        issues.append(f"{path} appears to contain a database connection string")


def _build_manifest(document: dict[str, Any]) -> SourceManifest:
    issues: list[str] = []
    _reject_secret_material(document, "manifest", issues)
    _reject_unknown_keys(
        document,
        "manifest",
        {
            "manifest_version",
            "adapter",
            "source",
            "extraction",
            "contract",
            "delivery",
            "controls",
            "activation",
        },
        issues,
    )

    manifest_version = _integer(
        document.get("manifest_version"), "manifest_version", issues, maximum=1
    )
    adapter = _mapping(document.get("adapter"), "adapter", issues)
    source = _mapping(document.get("source"), "source", issues)
    extraction = _mapping(document.get("extraction"), "extraction", issues)
    contract = _mapping(document.get("contract"), "contract", issues)
    delivery = _mapping(document.get("delivery"), "delivery", issues)
    controls = _mapping(document.get("controls"), "controls", issues)
    activation = _mapping(document.get("activation"), "activation", issues)
    _reject_unknown_keys(
        adapter, "adapter", {"id", "source_system", "owners", "change_ref"}, issues
    )
    _reject_unknown_keys(
        source,
        "source",
        {
            "engine",
            "connection_env",
            "approved_object",
            "source_timezone",
            "classification",
        },
        issues,
    )
    _reject_unknown_keys(
        extraction,
        "extraction",
        {
            "mode",
            "watermark_column",
            "tie_breaker_column",
            "initial_cursor",
            "batch_size",
            "query_timeout_seconds",
            "delete_semantics",
        },
        issues,
    )
    _reject_unknown_keys(
        contract,
        "contract",
        {
            "source_schema_version",
            "canonical_schema_version",
            "event_type",
            "field_map",
            "raw_columns",
            "preserve_approved_raw_fields",
        },
        issues,
    )
    _reject_unknown_keys(
        delivery,
        "delivery",
        {"transport", "landing_path_env", "checkpoint_path_env", "partition_key"},
        issues,
    )
    _reject_unknown_keys(
        controls,
        "controls",
        {
            "freshness_slo_minutes",
            "max_rejected_percent",
            "expected_max_records_per_run",
            "runbook_ref",
        },
        issues,
    )
    _reject_unknown_keys(activation, "activation", {"enabled"}, issues)

    adapter_id = _text(adapter.get("id"), "adapter.id", issues)
    source_system = _text(adapter.get("source_system"), "adapter.source_system", issues)
    if adapter_id and not _SOURCE_ID.fullmatch(adapter_id):
        issues.append("adapter.id must use lowercase letters, digits, underscores, or hyphens")
    if source_system and not _SOURCE_ID.fullmatch(source_system):
        issues.append(
            "adapter.source_system must use lowercase letters, digits, underscores, or hyphens"
        )
    owners_document = _mapping(adapter.get("owners"), "adapter.owners", issues)
    _reject_unknown_keys(owners_document, "adapter.owners", set(_REQUIRED_OWNERS), issues)
    owners = {
        role: _text(owners_document.get(role), f"adapter.owners.{role}", issues)
        for role in _REQUIRED_OWNERS
    }
    change_ref = _text(adapter.get("change_ref"), "adapter.change_ref", issues)

    engine = _text(source.get("engine"), "source.engine", issues).lower()
    connection_env = _text(source.get("connection_env"), "source.connection_env", issues)
    approved_object = _text(source.get("approved_object"), "source.approved_object", issues)
    source_timezone = _text(source.get("source_timezone"), "source.source_timezone", issues)
    classification = _text(source.get("classification"), "source.classification", issues)
    if connection_env and not _ENV_NAME.fullmatch(connection_env):
        issues.append("source.connection_env must name an uppercase environment variable")
    if approved_object and not _QUALIFIED_IDENTIFIER.fullmatch(approved_object):
        issues.append("source.approved_object must be an allowlisted qualified SQL identifier")
    if classification not in {"public", "internal", "confidential", "restricted"}:
        issues.append("source.classification is not recognized")

    extraction_mode = _text(
        extraction.get("mode"), "extraction.mode", issues
    ).lower()
    if extraction_mode != "watermark":
        issues.append("extraction.mode must be watermark for this template runtime")
    watermark_column = _text(
        extraction.get("watermark_column"), "extraction.watermark_column", issues
    )
    tie_breaker_column = _text(
        extraction.get("tie_breaker_column"), "extraction.tie_breaker_column", issues
    )
    _validate_identifier(watermark_column, "extraction.watermark_column", issues)
    _validate_identifier(tie_breaker_column, "extraction.tie_breaker_column", issues)
    initial = _mapping(extraction.get("initial_cursor"), "extraction.initial_cursor", issues)
    _reject_unknown_keys(
        initial, "extraction.initial_cursor", {"changed_at", "tie_breaker"}, issues
    )
    initial_cursor = KeysetCursor(
        changed_at=_utc_datetime(
            initial.get("changed_at"), "extraction.initial_cursor.changed_at", issues
        ),
        tie_breaker=str(initial.get("tie_breaker", "")),
    )
    batch_size = _integer(
        extraction.get("batch_size"),
        "extraction.batch_size",
        issues,
        maximum=10_000,
    )
    query_timeout_seconds = _integer(
        extraction.get("query_timeout_seconds"),
        "extraction.query_timeout_seconds",
        issues,
        maximum=900,
    )
    delete_semantics = _text(
        extraction.get("delete_semantics"), "extraction.delete_semantics", issues
    )

    source_schema_version = _integer(
        contract.get("source_schema_version"),
        "contract.source_schema_version",
        issues,
    )
    canonical_schema_version = _integer(
        contract.get("canonical_schema_version"),
        "contract.canonical_schema_version",
        issues,
    )
    event_type = _text(contract.get("event_type"), "contract.event_type", issues)
    field_map_document = _mapping(contract.get("field_map"), "contract.field_map", issues)
    field_map: dict[str, str] = {}
    for field in (*_REQUIRED_FIELDS, *_OPTIONAL_FIELDS):
        value = field_map_document.get(field)
        if value is None and field in _OPTIONAL_FIELDS:
            continue
        identifier = _text(value, f"contract.field_map.{field}", issues)
        _validate_identifier(identifier, f"contract.field_map.{field}", issues)
        field_map[field] = identifier
    unknown_fields = set(field_map_document).difference(_REQUIRED_FIELDS, _OPTIONAL_FIELDS)
    if unknown_fields:
        issues.append(
            "contract.field_map contains unsupported fields: "
            + ", ".join(sorted(unknown_fields))
        )
    raw_columns_document = contract.get("raw_columns")
    raw_columns: list[str] = []
    if not isinstance(raw_columns_document, list) or not raw_columns_document:
        issues.append("contract.raw_columns must be a non-empty array")
    else:
        for index, value in enumerate(raw_columns_document):
            identifier = _text(value, f"contract.raw_columns[{index}]", issues)
            _validate_identifier(identifier, f"contract.raw_columns[{index}]", issues)
            raw_columns.append(identifier)
    if len(raw_columns) != len(set(raw_columns)):
        issues.append("contract.raw_columns must not contain duplicates")
    missing_columns = set(field_map.values()).difference(raw_columns)
    if missing_columns:
        issues.append(
            "contract.raw_columns is missing mapped columns: "
            + ", ".join(sorted(missing_columns))
        )
    preserve_approved_raw_fields = contract.get("preserve_approved_raw_fields")
    if preserve_approved_raw_fields is not True:
        issues.append(
            "contract.preserve_approved_raw_fields must be true for Bronze replayability"
        )

    transport = _text(delivery.get("transport"), "delivery.transport", issues)
    landing_path_env = _text(
        delivery.get("landing_path_env"), "delivery.landing_path_env", issues
    )
    checkpoint_path_env = _text(
        delivery.get("checkpoint_path_env"), "delivery.checkpoint_path_env", issues
    )
    partition_key = _text(delivery.get("partition_key"), "delivery.partition_key", issues)
    if transport != "immutable_jsonl":
        issues.append("delivery.transport must be immutable_jsonl for this template runtime")
    for path, value in (
        ("delivery.landing_path_env", landing_path_env),
        ("delivery.checkpoint_path_env", checkpoint_path_env),
    ):
        if value and not _ENV_NAME.fullmatch(value):
            issues.append(f"{path} must name an uppercase environment variable")
    if partition_key != "customer_id":
        issues.append("delivery.partition_key must be customer_id")

    freshness_slo_minutes = _integer(
        controls.get("freshness_slo_minutes"),
        "controls.freshness_slo_minutes",
        issues,
        maximum=10_080,
    )
    max_rejected_percent = _number(
        controls.get("max_rejected_percent"),
        "controls.max_rejected_percent",
        issues,
        minimum=0.0,
        maximum=100.0,
    )
    expected_max_records_per_run = _integer(
        controls.get("expected_max_records_per_run"),
        "controls.expected_max_records_per_run",
        issues,
        maximum=100_000_000,
    )
    runbook_ref = _text(controls.get("runbook_ref"), "controls.runbook_ref", issues)
    enabled = activation.get("enabled")
    if not isinstance(enabled, bool):
        issues.append("activation.enabled must be true or false")
        enabled = False

    if issues:
        raise ManifestError(issues)
    return SourceManifest(
        manifest_version=manifest_version,
        adapter_id=adapter_id,
        source_system=source_system,
        owners=owners,
        change_ref=change_ref,
        engine=engine,
        connection_env=connection_env,
        approved_object=approved_object,
        source_timezone=source_timezone,
        classification=classification,
        extraction_mode=extraction_mode,
        watermark_column=watermark_column,
        tie_breaker_column=tie_breaker_column,
        initial_cursor=initial_cursor,
        batch_size=batch_size,
        query_timeout_seconds=query_timeout_seconds,
        delete_semantics=delete_semantics,
        source_schema_version=source_schema_version,
        canonical_schema_version=canonical_schema_version,
        event_type=event_type,
        field_map=field_map,
        raw_columns=tuple(raw_columns),
        preserve_approved_raw_fields=preserve_approved_raw_fields,
        transport=transport,
        landing_path_env=landing_path_env,
        checkpoint_path_env=checkpoint_path_env,
        partition_key=partition_key,
        freshness_slo_minutes=freshness_slo_minutes,
        max_rejected_percent=max_rejected_percent,
        expected_max_records_per_run=expected_max_records_per_run,
        runbook_ref=runbook_ref,
        enabled=enabled,
    )


def load_manifest(path: str | Path) -> SourceManifest:
    """Load a JSON manifest and fail closed on invalid or secret-bearing content."""

    manifest_path = Path(path)
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError([f"unable to read JSON manifest: {exc}"]) from exc
    if not isinstance(document, dict):
        raise ManifestError(["manifest root must be an object"])
    return _build_manifest(document)
