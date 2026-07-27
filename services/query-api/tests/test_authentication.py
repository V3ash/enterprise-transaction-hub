from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from transaction_query_api.auth import EntraTokenValidator, Principal
from transaction_query_api.config import Settings
from transaction_query_api.errors import AuthenticationRequired
from transaction_query_api.main import create_app


class StubTokenValidator:
    def __init__(self, principal: Principal) -> None:
        self.principal = principal
        self.last_token: str | None = None

    def validate(self, token: str) -> Principal:
        self.last_token = token
        return self.principal


def _entra_app(tmp_path: Path, principal: Principal) -> tuple[FastAPI, StubTokenValidator]:
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{(tmp_path / 'entra.db').as_posix()}",
        auth_mode="entra",
        entra_tenant_id="11111111-1111-1111-1111-111111111111",
        entra_audience="api://transaction-hub",
    )
    app = create_app(settings)
    validator = StubTokenValidator(principal)
    app.state.token_validator = validator
    return app, validator


@pytest.mark.integration
def test_development_mode_derives_offline_auth_context(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me", headers={"X-Dev-User": "dev@example.com"})

    assert response.status_code == 200
    assert response.json() == {
        "subject": "dev@example.com",
        "tenant_id": "local-development",
        "display_name": "dev@example.com",
        "scopes": ["Transactions.Read"],
        "roles": ["Transactions.Read.All"],
        "customer_ids": [],
        "unrestricted_customer_access": True,
        "auth_mode": "development",
    }


@pytest.mark.integration
def test_development_identity_still_enforces_permission(client: TestClient) -> None:
    response = client.get(
        "/api/v1/transactions",
        headers={"X-Dev-Scopes": "Unrelated.Scope", "X-Dev-Roles": ""},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "insufficient_permissions"


@pytest.mark.integration
def test_customer_claim_scope_filters_lists_and_hides_other_customers(
    client: TestClient, transaction_factory
) -> None:
    allowed = transaction_factory(customer_id="customer-allowed")
    denied = transaction_factory(customer_id="customer-denied")
    headers = {"X-Dev-Customer-IDs": "customer-allowed"}

    listed = client.get("/api/v1/transactions", headers=headers)
    explicit_denial = client.get(
        "/api/v1/transactions",
        params={"customer_id": "customer-denied"},
        headers=headers,
    )
    detail_denial = client.get(f"/api/v1/transactions/{denied.id}", headers=headers)

    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [allowed.id]
    assert explicit_denial.status_code == 404
    assert explicit_denial.json()["error"]["code"] == "resource_not_found"
    assert detail_denial.status_code == 404
    assert detail_denial.json()["error"]["code"] == "transaction_not_found"


@pytest.mark.integration
def test_transaction_access_fails_closed_without_customer_entitlement(
    client: TestClient,
) -> None:
    response = client.get(
        "/api/v1/transactions",
        headers={"X-Dev-Roles": ""},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "customer_scope_required"


@pytest.mark.integration
def test_entra_mode_keeps_health_public_but_requires_bearer_token(tmp_path: Path) -> None:
    principal = Principal(
        subject="user-1",
        tenant_id="11111111-1111-1111-1111-111111111111",
        display_name="Test User",
        scopes=frozenset({"Transactions.Read"}),
        roles=frozenset(),
        customer_ids=frozenset(),
        unrestricted_customer_access=False,
        auth_mode="entra",
    )
    app, _ = _entra_app(tmp_path, principal)

    with TestClient(app, raise_server_exceptions=False) as client:
        health = client.get("/health/live")
        protected = client.get("/api/v1/transactions")

    assert health.status_code == 200
    assert protected.status_code == 401
    assert protected.headers["www-authenticate"] == "Bearer"
    assert protected.json()["error"]["code"] == "authentication_required"


@pytest.mark.integration
def test_entra_mode_returns_403_when_scope_is_missing(tmp_path: Path) -> None:
    principal = Principal(
        subject="user-1",
        tenant_id="11111111-1111-1111-1111-111111111111",
        display_name="Test User",
        scopes=frozenset({"User.Read"}),
        roles=frozenset(),
        customer_ids=frozenset(),
        unrestricted_customer_access=False,
        auth_mode="entra",
    )
    app, validator = _entra_app(tmp_path, principal)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(
            "/api/v1/transactions", headers={"Authorization": "Bearer valid-token"}
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "insufficient_permissions"
    assert validator.last_token == "valid-token"


@pytest.mark.integration
def test_entra_mode_exposes_sanitized_authenticated_context(tmp_path: Path) -> None:
    principal = Principal(
        subject="entra-subject-42",
        tenant_id="11111111-1111-1111-1111-111111111111",
        display_name="Ada Architect",
        scopes=frozenset({"Transactions.Read", "profile"}),
        roles=frozenset({"Reader"}),
        customer_ids=frozenset({"customer-42"}),
        unrestricted_customer_access=False,
        auth_mode="entra",
    )
    app, validator = _entra_app(tmp_path, principal)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer signed-token"}
        )

    assert response.status_code == 200
    assert response.json() == {
        "subject": "entra-subject-42",
        "tenant_id": "11111111-1111-1111-1111-111111111111",
        "display_name": "Ada Architect",
        "scopes": ["Transactions.Read", "profile"],
        "roles": ["Reader"],
        "customer_ids": ["customer-42"],
        "unrestricted_customer_access": False,
        "auth_mode": "entra",
    }
    assert validator.last_token == "signed-token"


@pytest.mark.unit
def test_entra_validator_verifies_a_real_rs256_token_without_network(monkeypatch) -> None:
    settings = Settings(
        environment="test",
        auth_mode="entra",
        entra_tenant_id="11111111-1111-1111-1111-111111111111",
        entra_audience="api://transaction-hub",
        auth_clock_skew_seconds=0,
    )
    validator = EntraTokenValidator(settings)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        {
            "sub": "signed-user",
            "tid": settings.entra_tenant_id,
            "iss": settings.resolved_entra_issuer,
            "aud": settings.entra_audience,
            "iat": now,
            "exp": now + 300,
            "scp": "profile Transactions.Read",
            "name": "Signed User",
            "customer_ids": ["customer-1", "customer-2"],
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "offline-test-key"},
    )
    monkeypatch.setattr(
        validator.jwks_client,
        "get_signing_key_from_jwt",
        lambda supplied: SimpleNamespace(key=private_key.public_key()),
    )

    principal = validator.validate(token)

    assert principal.subject == "signed-user"
    assert principal.display_name == "Signed User"
    assert principal.has_permission("Transactions.Read")
    assert principal.customer_ids == frozenset({"customer-1", "customer-2"})


@pytest.mark.unit
def test_entra_validator_rejects_expired_token_without_leaking_details(monkeypatch) -> None:
    settings = Settings(
        environment="test",
        auth_mode="entra",
        entra_tenant_id="11111111-1111-1111-1111-111111111111",
        entra_audience="api://transaction-hub",
        auth_clock_skew_seconds=0,
    )
    validator = EntraTokenValidator(settings)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        {
            "sub": "expired-user",
            "tid": settings.entra_tenant_id,
            "iss": settings.resolved_entra_issuer,
            "aud": settings.entra_audience,
            "iat": now - 600,
            "exp": now - 300,
        },
        private_key,
        algorithm="RS256",
    )
    monkeypatch.setattr(
        validator.jwks_client,
        "get_signing_key_from_jwt",
        lambda supplied: SimpleNamespace(key=private_key.public_key()),
    )

    with pytest.raises(AuthenticationRequired, match="invalid or expired"):
        validator.validate(token)


@pytest.mark.unit
def test_production_configuration_cannot_use_development_authentication() -> None:
    with pytest.raises(ValidationError, match="auth_mode must be 'entra'"):
        Settings(environment="production", auth_mode="development")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("unsafe_override", "expected_error"),
    [
        ({"auto_create_schema": True}, "auto_create_schema must be false"),
        ({"seed_demo_data": True}, "seed_demo_data must be false"),
        ({"database_url": "sqlite:///production.db"}, "SQLite is not supported"),
    ],
)
def test_production_configuration_rejects_unsafe_runtime_shortcuts(
    unsafe_override: dict[str, object], expected_error: str
) -> None:
    production_configuration: dict[str, object] = {
        "environment": "production",
        "auth_mode": "entra",
        "entra_tenant_id": "11111111-1111-1111-1111-111111111111",
        "entra_audience": "api://transaction-hub",
        "database_url": "postgresql+psycopg://api@example.test/transactions",
        "auto_create_schema": False,
        "seed_demo_data": False,
    }
    production_configuration.update(unsafe_override)

    with pytest.raises(ValidationError, match=expected_error):
        Settings(**production_configuration)
