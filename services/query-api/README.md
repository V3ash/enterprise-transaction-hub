# Transaction Query API

FastAPI read model for the Enterprise Transaction Hub. It exposes paginated transaction
search, currency-safe aggregate summaries, category statistics, and Kubernetes-compatible
health probes. The service runs with SQLite for a zero-dependency demo and supports PostgreSQL
through the same SQLAlchemy data-access layer.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
QUERY_API_AUTO_CREATE_SCHEMA=false QUERY_API_SEED_DEMO_DATA=true query-api
```

Open `http://localhost:8080/docs`. All configuration uses the `QUERY_API_` prefix. Key settings
are `QUERY_API_DATABASE_URL`, `QUERY_API_AUTO_CREATE_SCHEMA`,
`QUERY_API_SEED_DEMO_DATA`, `QUERY_API_ENVIRONMENT`, `QUERY_API_HOST`, and `QUERY_API_PORT`.
In production, use a PostgreSQL URL such as
`postgresql+psycopg://user:password@postgres:5432/transactions`, execute `alembic upgrade head`
as a release migration, and set `QUERY_API_AUTO_CREATE_SCHEMA=false`.

## Authentication

`/api/v1/*` is protected while `/health/live` and `/health/ready` remain public for Container
Apps probes. Local and test environments default to `QUERY_API_AUTH_MODE=development`; the API
derives an offline `local-developer` identity with `Transactions.Read`. `X-Dev-User` and
`X-Dev-Scopes` may be used to exercise identities locally. The development identity is
unrestricted by default; set `X-Dev-Customer-IDs` to a comma/space-separated allowlist to test
customer-scoped behavior, or `X-Dev-Roles` to exercise application roles. The application
rejects development authentication when `QUERY_API_ENVIRONMENT` is `staging` or `production`.

For Microsoft Entra ID defense in depth behind API Management, configure:

```text
QUERY_API_AUTH_MODE=entra
QUERY_API_ENTRA_TENANT_ID=<tenant-guid>
QUERY_API_ENTRA_AUDIENCE=<application-id-or-app-id-uri>
QUERY_API_ENTRA_REQUIRED_SCOPE=Transactions.Read
QUERY_API_ENTRA_UNRESTRICTED_ROLE=Transactions.Read.All
QUERY_API_ENTRA_CUSTOMER_IDS_CLAIM=customer_ids
```

The standard tenant issuer and JWKS endpoint are derived automatically. Sovereign-cloud or
custom values can be supplied with `QUERY_API_ENTRA_ISSUER` and `QUERY_API_ENTRA_JWKS_URL`.
Signing keys are cached in-process, signatures are restricted to RS256, and issuer, audience,
tenant, expiry, issued-at time, subject, and required scope/application role are validated.
The configured customer claim (with `customer_id` fallback) scopes list, summary, category, and
detail reads. An explicitly unauthorized customer/filter is a non-enumerating `404`; a caller
with no entitlement fails closed with `403`. `Transactions.Read.All` is reserved for explicitly
unrestricted service/operator access.

## Freshness contract

Summary and category responses include `freshness.as_of`, `data_from`, `data_to`, `is_stale`,
and `threshold_seconds`. In a deployed serving projection, `as_of` is the last-successful
`projection_status` watermark, written only after both publisher data writes succeed. Local/demo
data falls back to the latest record create time, and the range uses transaction event time. A
successfully projected empty dataset is fresh with a non-null watermark and null data bounds;
an empty local/unpublished dataset has null timestamps and `is_stale: true`.
Configure the stale threshold with `QUERY_API_FRESHNESS_THRESHOLD_SECONDS` (default: 900).

## Docker

```bash
docker build -t transaction-query-api .
docker run --rm -p 8080:8080 -e QUERY_API_SEED_DEMO_DATA=true transaction-query-api
```

The image runs as an unprivileged user, includes Alembic, and has a readiness health check. A
release pipeline can run the same image with `alembic upgrade head` before starting the app.

## Test

```bash
pip install -e ".[dev]"
pytest --cov=transaction_query_api --cov-report=term-missing
ruff check .
```

Tests use an isolated SQLite database and require no Azure or Databricks credentials.
