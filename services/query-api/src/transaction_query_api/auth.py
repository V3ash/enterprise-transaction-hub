from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError, PyJWKClient, PyJWKClientError

from .config import Settings
from .errors import AuthenticationRequired, InsufficientPermissions

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="MicrosoftEntraBearer",
    description="Microsoft Entra ID OAuth 2.0 access token",
)
DEV_IDENTITY_PATTERN = re.compile(r"^[A-Za-z0-9@._:-]{1,128}$")
CUSTOMER_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


@dataclass(frozen=True, slots=True)
class Principal:
    subject: str
    tenant_id: str | None
    display_name: str | None
    scopes: frozenset[str]
    roles: frozenset[str]
    customer_ids: frozenset[str]
    unrestricted_customer_access: bool
    auth_mode: str

    def has_permission(self, permission: str) -> bool:
        return (
            permission in self.scopes
            or permission in self.roles
            or f"{permission}.All" in self.roles
        )

    def can_access_customer(self, customer_id: str) -> bool:
        return self.unrestricted_customer_access or customer_id in self.customer_ids


class TokenValidator(Protocol):
    def validate(self, token: str) -> Principal: ...


class EntraTokenValidator:
    """Validate Entra access tokens with PyJWT's in-process JWKS cache."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.jwks_client = PyJWKClient(
            settings.resolved_entra_jwks_url,
            cache_keys=True,
            max_cached_keys=16,
            cache_jwk_set=True,
            lifespan=settings.jwks_cache_seconds,
            timeout=5,
        )

    def validate(self, token: str) -> Principal:
        try:
            signing_key = self.jwks_client.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.settings.entra_audience,
                issuer=self.settings.resolved_entra_issuer,
                leeway=self.settings.auth_clock_skew_seconds,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "tid"]},
            )
        except (InvalidTokenError, PyJWKClientError, ValueError, TypeError) as exc:
            raise AuthenticationRequired("The bearer token is invalid or expired.") from exc

        tenant_id = str(claims["tid"])
        if tenant_id.casefold() != str(self.settings.entra_tenant_id).casefold():
            raise AuthenticationRequired("The bearer token was issued by an unexpected tenant.")

        raw_scopes = claims.get("scp", "")
        scopes = (
            frozenset(raw_scopes.split()) if isinstance(raw_scopes, str) else frozenset()
        )
        raw_roles = claims.get("roles", [])
        roles = (
            frozenset(str(role) for role in raw_roles)
            if isinstance(raw_roles, list)
            else frozenset()
        )
        raw_customer_ids = claims.get(self.settings.entra_customer_ids_claim)
        if raw_customer_ids is None and self.settings.entra_customer_ids_claim != "customer_id":
            raw_customer_ids = claims.get("customer_id")
        customer_ids = _customer_ids(raw_customer_ids)
        display_name = claims.get("name") or claims.get("preferred_username")
        return Principal(
            subject=str(claims["sub"]),
            tenant_id=tenant_id,
            display_name=str(display_name) if display_name else None,
            scopes=scopes,
            roles=roles,
            customer_ids=customer_ids,
            unrestricted_customer_access=(
                self.settings.entra_unrestricted_role in roles
            ),
            auth_mode="entra",
        )


def _customer_ids(value: object) -> frozenset[str]:
    if isinstance(value, str):
        candidates = value.replace(",", " ").split()
    elif isinstance(value, list):
        candidates = [str(item) for item in value]
    else:
        candidates = []
    return frozenset(
        candidate for candidate in candidates if CUSTOMER_ID_PATTERN.fullmatch(candidate)
    )


def _development_principal(request: Request, settings: Settings) -> Principal:
    supplied_identity = request.headers.get("X-Dev-User", "local-developer")
    subject = (
        supplied_identity
        if DEV_IDENTITY_PATTERN.fullmatch(supplied_identity)
        else "local-developer"
    )
    supplied_scopes = request.headers.get("X-Dev-Scopes", settings.entra_required_scope)
    scopes = frozenset(supplied_scopes.replace(",", " ").split())
    customer_ids_header = request.headers.get("X-Dev-Customer-IDs")
    customer_ids = _customer_ids(customer_ids_header)
    default_roles = "" if customer_ids_header is not None else settings.entra_unrestricted_role
    supplied_roles = request.headers.get("X-Dev-Roles", default_roles)
    roles = frozenset(supplied_roles.replace(",", " ").split())
    return Principal(
        subject=subject,
        tenant_id="local-development",
        display_name=subject,
        scopes=scopes,
        roles=roles,
        customer_ids=customer_ids,
        unrestricted_customer_access=settings.entra_unrestricted_role in roles,
        auth_mode="development",
    )


def require_principal(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ] = None,
) -> Principal:
    """Resolve an authenticated principal and enforce the configured read permission."""

    settings: Settings = request.app.state.settings
    if settings.auth_mode == "development":
        principal = _development_principal(request, settings)
    else:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise AuthenticationRequired()
        validator: TokenValidator = request.app.state.token_validator
        principal = validator.validate(credentials.credentials)

    if not (
        principal.has_permission(settings.entra_required_scope)
        or principal.unrestricted_customer_access
    ):
        raise InsufficientPermissions(settings.entra_required_scope)
    request.state.principal = principal
    return principal
