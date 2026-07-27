from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.headers = headers or {}


class TransactionNotFound(ApiError):
    def __init__(self, transaction_id: str) -> None:
        super().__init__(
            status_code=404,
            code="transaction_not_found",
            message=f"Transaction '{transaction_id}' was not found.",
        )


class ResourceNotFound(ApiError):
    def __init__(self) -> None:
        super().__init__(
            status_code=404,
            code="resource_not_found",
            message="The requested resource was not found.",
        )


class InvalidFilter(ApiError):
    def __init__(self, message: str, *, field: str | None = None) -> None:
        detail = {"field": field, "issue": message}
        super().__init__(
            status_code=422,
            code="invalid_filter",
            message="One or more transaction filters are invalid.",
            details=[detail],
        )


class DependencyUnavailable(ApiError):
    def __init__(self) -> None:
        super().__init__(
            status_code=503,
            code="dependency_unavailable",
            message="A required service dependency is unavailable.",
        )


class AuthenticationRequired(ApiError):
    def __init__(self, message: str = "A valid bearer token is required.") -> None:
        super().__init__(
            status_code=401,
            code="authentication_required",
            message=message,
            headers={"WWW-Authenticate": "Bearer"},
        )


class InsufficientPermissions(ApiError):
    def __init__(self, required_scope: str) -> None:
        super().__init__(
            status_code=403,
            code="insufficient_permissions",
            message=f"The '{required_scope}' permission is required.",
        )


class CustomerScopeRequired(ApiError):
    def __init__(self) -> None:
        super().__init__(
            status_code=403,
            code="customer_scope_required",
            message="The caller has no authorized customer scope.",
        )
