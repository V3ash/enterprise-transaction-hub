from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from sqlalchemy.orm import Session

from .auth import Principal
from .database import Database
from .errors import (
    CustomerScopeRequired,
    DependencyUnavailable,
    InvalidFilter,
    ResourceNotFound,
    TransactionNotFound,
)
from .repository import TransactionFilters, TransactionRepository
from .schemas import (
    AuthContext,
    CategoryList,
    ErrorResponse,
    HealthResponse,
    SortOrder,
    SummaryGroupBy,
    TransactionDirection,
    TransactionPage,
    TransactionRead,
    TransactionSortField,
    TransactionSummary,
)

ERROR_RESPONSES = {
    404: {"model": ErrorResponse, "description": "Resource not found"},
    422: {"model": ErrorResponse, "description": "Invalid request"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
    503: {"model": ErrorResponse, "description": "Dependency unavailable"},
}

health_router = APIRouter(tags=["health"])
AUTH_ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Authentication required"},
    403: {"model": ErrorResponse, "description": "Required permission missing"},
}
transaction_router = APIRouter(
    prefix="/transactions", tags=["transactions"], responses=AUTH_ERROR_RESPONSES
)
auth_router = APIRouter(
    prefix="/auth", tags=["authentication"], responses=AUTH_ERROR_RESPONSES
)


def get_session(request: Request) -> Iterator[Session]:
    database: Database = request.app.state.database
    yield from database.session()


def get_repository(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> TransactionRepository:
    return TransactionRepository(
        session,
        freshness_threshold_seconds=(
            request.app.state.settings.freshness_threshold_seconds
        ),
    )


def build_filters(
    *,
    customer_id: str | None,
    customer_ids: frozenset[str] | None = None,
    category: str | None,
    source: str | None,
    currency: str | None,
    direction: TransactionDirection | None,
    posted_from: datetime | None,
    posted_to: datetime | None,
    min_amount: Decimal | None,
    max_amount: Decimal | None,
) -> TransactionFilters:
    if posted_from is not None and posted_from.tzinfo is None:
        raise InvalidFilter("The 'from' timestamp must include a timezone.", field="from")
    if posted_to is not None and posted_to.tzinfo is None:
        raise InvalidFilter("The 'to' timestamp must include a timezone.", field="to")
    if posted_from is not None and posted_to is not None and posted_from > posted_to:
        raise InvalidFilter("The 'from' timestamp must not be later than 'to'.", field="from")
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise InvalidFilter("min_amount must not be greater than max_amount.", field="min_amount")

    return TransactionFilters(
        customer_id=customer_id,
        customer_ids=customer_ids,
        category=category,
        source=source,
        currency=currency.upper() if currency else None,
        direction=direction,
        posted_from=posted_from,
        posted_to=posted_to,
        min_amount=min_amount,
        max_amount=max_amount,
    )


def get_filters(
    request: Request,
    customer_id: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    category: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
    source: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
    currency: Annotated[str | None, Query(pattern=r"^[A-Za-z]{3}$")] = None,
    direction: TransactionDirection | None = None,
    posted_from: Annotated[datetime | None, Query(alias="from")] = None,
    posted_to: Annotated[datetime | None, Query(alias="to")] = None,
    min_amount: Annotated[Decimal | None, Query(ge=0)] = None,
    max_amount: Annotated[Decimal | None, Query(ge=0)] = None,
) -> TransactionFilters:
    principal: Principal = request.state.principal
    if not principal.unrestricted_customer_access:
        if not principal.customer_ids:
            raise CustomerScopeRequired()
        if customer_id is not None and not principal.can_access_customer(customer_id):
            raise ResourceNotFound()

    return build_filters(
        customer_id=customer_id,
        customer_ids=(
            None if principal.unrestricted_customer_access else principal.customer_ids
        ),
        category=category,
        source=source,
        currency=currency,
        direction=direction,
        posted_from=posted_from,
        posted_to=posted_to,
        min_amount=min_amount,
        max_amount=max_amount,
    )


@health_router.get("/health/live", response_model=HealthResponse)
def liveness(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(
        status="ok", service=settings.service_name, environment=settings.environment
    )


@health_router.get(
    "/health/ready", response_model=HealthResponse, responses={503: ERROR_RESPONSES[503]}
)
def readiness(request: Request) -> HealthResponse:
    try:
        request.app.state.database.ping()
    except Exception as exc:
        raise DependencyUnavailable() from exc
    settings = request.app.state.settings
    return HealthResponse(
        status="ok", service=settings.service_name, environment=settings.environment
    )


@auth_router.get("/me", response_model=AuthContext)
def auth_context(request: Request) -> AuthContext:
    principal: Principal = request.state.principal
    return AuthContext(
        subject=principal.subject,
        tenant_id=principal.tenant_id,
        display_name=principal.display_name,
        scopes=sorted(principal.scopes),
        roles=sorted(principal.roles),
        customer_ids=sorted(principal.customer_ids),
        unrestricted_customer_access=principal.unrestricted_customer_access,
        auth_mode=principal.auth_mode,
    )


@transaction_router.get(
    "/summary",
    response_model=TransactionSummary,
    responses={
        404: ERROR_RESPONSES[404],
        422: ERROR_RESPONSES[422],
        500: ERROR_RESPONSES[500],
    },
)
def transaction_summary(
    repository: Annotated[TransactionRepository, Depends(get_repository)],
    filters: Annotated[TransactionFilters, Depends(get_filters)],
    group_by: SummaryGroupBy = SummaryGroupBy.CATEGORY,
) -> TransactionSummary:
    return repository.summarize(filters, group_by=group_by)


@transaction_router.get(
    "/categories",
    response_model=CategoryList,
    responses={
        404: ERROR_RESPONSES[404],
        422: ERROR_RESPONSES[422],
        500: ERROR_RESPONSES[500],
    },
)
def category_list(
    repository: Annotated[TransactionRepository, Depends(get_repository)],
    filters: Annotated[TransactionFilters, Depends(get_filters)],
) -> CategoryList:
    return CategoryList(
        items=repository.categories(filters),
        freshness=repository.freshness(filters),
    )


@transaction_router.get(
    "",
    response_model=TransactionPage,
    responses={
        404: ERROR_RESPONSES[404],
        422: ERROR_RESPONSES[422],
        500: ERROR_RESPONSES[500],
    },
)
def transaction_list(
    request: Request,
    repository: Annotated[TransactionRepository, Depends(get_repository)],
    filters: Annotated[TransactionFilters, Depends(get_filters)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 25,
    sort_by: TransactionSortField = TransactionSortField.POSTED_AT,
    sort_order: SortOrder = SortOrder.DESC,
) -> TransactionPage:
    if page_size > request.app.state.settings.max_page_size:
        raise InvalidFilter(
            f"page_size must not exceed {request.app.state.settings.max_page_size}.",
            field="page_size",
        )
    return repository.list(
        filters,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@transaction_router.get(
    "/{transaction_id}",
    response_model=TransactionRead,
    responses={404: ERROR_RESPONSES[404], 422: ERROR_RESPONSES[422]},
)
def transaction_detail(
    request: Request,
    repository: Annotated[TransactionRepository, Depends(get_repository)],
    transaction_id: Annotated[str, Path(min_length=1, max_length=64)],
) -> TransactionRead:
    transaction = repository.get(transaction_id)
    if transaction is None:
        raise TransactionNotFound(transaction_id)
    principal: Principal = request.state.principal
    if not principal.can_access_customer(transaction.customer_id):
        raise TransactionNotFound(transaction_id)
    return TransactionRead.model_validate(transaction)
