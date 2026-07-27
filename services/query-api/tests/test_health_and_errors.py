from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_liveness_and_security_headers(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Correlation-ID": "test-run-123"})

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "transaction-query-api",
        "environment": "test",
    }
    assert response.headers["x-correlation-id"] == "test-run-123"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_unsafe_correlation_id_is_replaced(client: TestClient) -> None:
    response = client.get("/health/live", headers={"X-Correlation-ID": "contains spaces"})

    assert response.status_code == 200
    assert response.headers["x-correlation-id"] != "contains spaces"
    uuid.UUID(response.headers["x-correlation-id"])


def test_readiness_reports_database_failure(
    client: TestClient, app: FastAPI, monkeypatch
) -> None:
    def unavailable() -> None:
        raise RuntimeError("database details that must not be leaked")

    monkeypatch.setattr(app.state.database, "ping", unavailable)
    response = client.get("/health/ready", headers={"X-Correlation-ID": "ready-check"})

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "dependency_unavailable",
            "message": "A required service dependency is unavailable.",
            "correlation_id": "ready-check",
            "details": [],
        }
    }


def test_framework_validation_uses_error_contract(client: TestClient) -> None:
    response = client.get("/api/v1/transactions?page=0")

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["message"] == "The request did not pass validation."
    assert body["correlation_id"] == response.headers["x-correlation-id"]
    assert body["details"][0]["field"] == "page"


def test_root_exposes_service_metadata(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "service": "transaction-query-api",
        "version": "0.1.0",
        "documentation": "/docs",
    }
