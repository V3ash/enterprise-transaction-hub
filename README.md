# Enterprise Transaction Hub

**From fragmented transaction feeds to one trusted API, delivered with production-minded
DevOps.**

I built this as a production-grade reference implementation around a simple business problem:
transactions arrive from different systems in different formats, but the people and services
using that data need one consistent, reliable view.

I wanted this submission to show more than a working endpoint. I approached it as I would a
real delivery: understand the outcome, govern the data, expose a focused backend API, automate
the quality controls, and make every release traceable. The result is a Python transaction hub
that:

- ingests two mock source contracts: Source A as JSON Lines and Source B as CSV;
- normalizes, validates, categorizes, and deduplicates transactions with source lineage;
- builds governed Bronze, Silver, quarantine, and Gold data products in Databricks;
- publishes a rebuildable PostgreSQL read model through a secure FastAPI service; and
- defines the Azure infrastructure and controlled Azure DevOps delivery path as code.

> **Deployment status:** the local API, Docker, Compose, and automated test paths are runnable
> without cloud credentials. Azure, Databricks, and enterprise release assets are provided and
> testable, but I do not claim that a live production landing zone has been deployed or
> certified.

## Submission profile

| Item | Value |
|---|---|
| Project | Transaction Aggregation API |
| Programming language | Python 3.12.13 (plus SQL, Terraform HCL, and YAML) |
| Area | Backend |
| Engineering focus | Cloud data platform, Azure/Databricks integration, DevOps, security, and operability |

## The journey: from a business ask to an operated service

```mermaid
flowchart LR
    B["Business outcome\nOne trusted transaction view"] --> S["Source contracts\nJSON Lines + CSV"]
    S --> D["Governed data product\nBronze -> Silver -> Gold"]
    D --> R["Serving model\nPostgreSQL"]
    R --> A["Transaction API\nFastAPI"]
    A --> O["Operate and improve\nHealth, freshness, logs"]
    C["Azure DevOps"] --> Q["Test, scan, package"]
    Q --> P["Plan, approve, promote"]
    P --> O
```

The story I would tell a business stakeholder, database team, or engineering panel is:

1. **The business defines the outcome:** one trusted view of customer transactions.
2. **The data contract defines trust:** both source formats are mapped into one canonical model,
   with lineage, validation, quarantine, deterministic categories, and deduplication.
3. **The backend makes the data useful:** FastAPI provides secure search, transaction detail,
   category views, grouped summaries, health checks, and a documented OpenAPI contract.
4. **DevOps builds the delivery runway:** pull requests prove quality; immutable release
   candidates move through planned, approved, and observable deployments.
5. **People retain control:** the pipeline automates repeatable work, while protected
   Environments keep development and production promotion deliberate and auditable.

## DevOps at a glance

I treated DevOps as part of the solution from the start, not as a final deployment task.
`azure-pipelines.yml` expresses the path from a code change to a controlled release:

```text
Commit / pull request
  -> lint and automated tests
  -> security and infrastructure scans
  -> build once and smoke-test the container
  -> generate the SBOM and immutable release artifacts
  -> create a checksum-bound Terraform plan
  -> require a protected Environment approval
  -> migrate, deploy, and verify development
  -> promote the same image digest to production
```

An ordinary CI or pull-request run provisions nothing. Deployment is opt-in, workload identity
avoids stored Azure credentials, infrastructure plans are tied to the source commit, database
migrations run separately, and the same container image digest is promoted between
environments. Trivy HIGH/CRITICAL findings are enforced; Checkov is currently advisory. The
detailed service connections, agent pools, variables, approvals, and first-run sequence are in
the [Azure DevOps setup guide](docs/azure-devops-setup.md).

## Architecture

```mermaid
flowchart LR
    A["Mock source A\nJSON Lines"] --> V["Unity Catalog Volumes"]
    B["Mock source B\nCSV"] --> V
    V --> L["Lakeflow Declarative Pipeline"]
    L --> Z["Bronze\nraw + lineage"]
    Z --> S["Silver\ncanonical + quality + categories"]
    S --> G["Gold\ndeduplicated detail + aggregates"]
    G --> P["Governed JDBC projection"]
    P --> DB["PostgreSQL read model"]
    DB --> API["FastAPI query API\nAzure Container Apps"]
    EH["Azure Event Hubs\nIaC integration foundation"] -. "future streaming adapter" .-> L
    AZDO["Azure Repos + Pipelines"] --> TF["Terraform + immutable image + bundle"]
    TF --> V
    TF --> API
```

The executable Databricks path uses the two file sources. Terraform also creates Event Hubs as
an integration seam, but this repository does **not** claim an implemented event producer or
Event Hubs-to-Lakeflow source. Delta/Unity Catalog is the analytical system of record;
PostgreSQL is a rebuildable, low-latency serving projection. See the
[architecture overview](docs/architecture.md) for contracts, boundaries, and target-state
controls. A tested, disabled-by-default [database source-adapter template](templates/source-adapter/README.md)
now provides the onboarding manifest and local extraction core; it is not deployed or wired to
Lakeflow until a real source completes the approval and canary process in the
[source onboarding guide](docs/source-onboarding.md).

## What I built

- Two source contracts: JSON Lines and CSV, with generated synthetic fixtures and preserved
  source lineage.
- A copyable database source-adapter template with safe keyset pagination, deterministic
  immutable accepted/rejected batches, secret-free manifest validation, and
  publish-before-checkpoint retry behavior.
- Lakeflow Spark Declarative Pipelines using Bronze, Silver, quarantine, and Gold layers.
- Canonical normalization, decimal-safe money handling, deterministic categories, stable IDs,
  cross-source deduplication, duplicate audit, and data-quality expectations.
- Gold detail plus customer/category and account-flow aggregates.
- Idempotent PostgreSQL projection through narrow ingest views and triggers.
- FastAPI endpoints for filtered/paginated transactions, transaction detail, categories, and
  currency-safe summaries grouped by category, source, or currency.
- Public liveness/readiness probes; structured errors, correlation IDs, response security
  headers, bounded page sizes, and Alembic migrations.
- Separate PostgreSQL identities for privileged migrations, read-only API access, and narrow
  projection publishing; deployment material is held in Key Vault and passed ephemerally.
- Local development identity plus Microsoft Entra JWT validation for deployed environments
  (RS256, issuer, audience, tenant, time, scope/application-role, and cached JWKS checks).
- Customer access derived from Entra `customer_id`/`customer_ids` claims, with the
  `Transactions.Read.All` application role reserved for unrestricted service/operator reads;
  the local development principal defaults to unrestricted test access.
- Summary and category responses carry a `freshness` contract with `as_of`, `data_from`,
  `data_to`, `is_stale`, and `threshold_seconds`. A governed projection watermark advances only
  after both publisher data writes succeed; local/demo mode falls back to record create time.
- Terraform for the application-owned Azure foundation: monitoring, networking, VNet-injected
  Databricks, ADLS Gen2, Event Hubs, Key Vault, private PostgreSQL, ACR, Container Apps, managed
  identities, and Unity Catalog objects, Volumes, and grants.
- An isolated Bicep interview profile with Basic ACR, Consumption Container Apps, managed
  identity, capped logs, scale-to-zero, public Swagger, and synthetic SQLite data.
- Databricks Declarative Automation Bundle resources for the pipeline and paused
  refresh/publish job, with a separate per-environment service-principal run identity.
- Azure Pipelines quality gates, Terraform plan/apply separation, workload-identity service
  connections, protected Environments, checksum-bound plans, build-once image promotion,
  Trivy scanning, and an SPDX SBOM.

## Build and run the Dockerfile

Prerequisite: Docker Engine/Desktop. Run these commands from the repository root. This
standalone smoke path uses the image's embedded SQLite default, creates its schema, and seeds
ten synthetic transactions across two mock source systems; it requires no cloud credentials or
external database.

```bash
docker build --tag enterprise-transaction-query-api:local .
docker run --detach --rm \
  --name enterprise-transaction-query-api \
  --publish 127.0.0.1:8080:8080 \
  --env QUERY_API_SEED_DEMO_DATA=true \
  enterprise-transaction-query-api:local
curl --fail --retry 20 --retry-all-errors --retry-delay 1 \
  http://localhost:8080/health/ready
curl --fail http://localhost:8080/api/v1/transactions
docker stop enterprise-transaction-query-api
```

Open [http://localhost:8080/docs](http://localhost:8080/docs) while the container is running
to inspect and call the OpenAPI contract. Use the Compose path below for the production-like
PostgreSQL and explicit migration workflow.

## Quick start with Docker Compose

Prerequisites: Docker Engine/Desktop with Compose v2.33.1 or newer. No Azure or Databricks
credentials are required.

```bash
docker compose up --build -d
docker compose ps
curl --fail --retry 20 --retry-all-errors --retry-delay 1 \
  http://localhost:8080/health/ready
```

Open [http://localhost:8080/docs](http://localhost:8080/docs) for Swagger UI. Compose starts
PostgreSQL, applies `alembic upgrade head`, and then starts the API with ten synthetic demo
transactions. PostgreSQL and migrations remain only on the internal backend network; the API
also joins a separate frontend bridge so its loopback-bound port is reachable from the host. The
API container runs as UID/GID `10001`, with a read-only filesystem and `no-new-privileges`.

Useful commands:

```bash
docker compose logs migrate query-api
docker compose down
```

The Compose profile proves the production-like PostgreSQL/API serving path. It does not emulate
Databricks: the two-source transformation path is exercised by the pipeline tests and is
deployed through the Databricks bundle.

## API examples

Development authentication grants `Transactions.Read` by default. The optional headers below
make the local caller explicit; they are not accepted as authentication in Entra mode.

```bash
curl -H "X-Dev-User: reviewer@example.test" \
  "http://localhost:8080/api/v1/auth/me"

curl -H "X-Dev-User: reviewer@example.test" \
  "http://localhost:8080/api/v1/transactions?customer_id=customer-1001&page_size=10"

curl -H "X-Dev-User: reviewer@example.test" \
  "http://localhost:8080/api/v1/transactions/summary?customer_id=customer-1001&group_by=category"

curl -H "X-Dev-User: reviewer@example.test" \
  "http://localhost:8080/api/v1/transactions/categories?customer_id=customer-1001"

curl -H "X-Dev-User: reviewer@example.test" \
  "http://localhost:8080/api/v1/transactions/10000000-0000-4000-8000-000000000001"
```

Search filters also include `source`, `currency`, `direction`, `from`, `to`, `min_amount`, and
`max_amount`; results support `sort_by`, `sort_order`, `page`, and bounded `page_size`.
Add `-H "X-Dev-Customer-IDs: customer-1001"` locally to exercise a customer-scoped identity;
omitting that header keeps the default unrestricted development principal.
Customer-scoped Entra callers may query only customer IDs present in their token claims;
`Transactions.Read.All` is required for unrestricted service/operator queries. Explicit
unauthorized filters/details return a non-enumerating `404`, while a token with no customer
entitlement fails closed with `403`. Aggregate and category responses report their
projection/event-time window and stale status under `freshness`. A successfully projected empty
dataset is fresh with non-null `as_of` and null data bounds; a local/unpublished empty dataset
with no watermark has null timestamps and `is_stale: true`.

## Run the tests

Prerequisite: Python 3.12.13. The test suites use SQLite and pure Python fixtures, so they need no
cloud credentials.

```bash
python -m venv .venv
source .venv/bin/activate                 # PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --require-hashes \
  --requirement services/query-api/requirements-dev.lock
python -m pip install --require-hashes \
  --requirement databricks/requirements-dev.lock

ruff check services/query-api databricks tests/pipeline scripts \
  templates/source-adapter tests/source_adapter
pytest services/query-api/tests \
  --cov=transaction_query_api \
  --cov-report=term-missing
pytest tests/pipeline tests/source_adapter
```

The API suite enforces at least 85% branch coverage. Tests cover authentication, error and
health contracts, migrations, customer authorization, freshness, filtering, pagination,
summaries, normalization, categorization, deduplication, asset contracts, and invalid data
behavior. Source-adapter tests additionally cover manifest safety, allowlisted parameterized
database reads, same-timestamp keyset pagination, source mapping, accepted/rejected landing,
checkpoint ordering, deterministic crash retry, and mutation detection. The broader release
strategy is in
[docs/test-strategy.md](docs/test-strategy.md).

## Deploy with Azure DevOps

This is where the engineering becomes a controlled delivery. The checked-in
`azure-pipelines.yml` targets **Azure Repos and Azure Pipelines** and supports an isolated
interview demo plus enterprise `dev` and `prod` paths. It validates the API and lakehouse logic,
checks Terraform and Bicep, builds and smoke-tests the container, scans it with Trivy, creates
an SPDX SBOM, and publishes a checksum-bound release candidate.

Every deployment parameter defaults to `false`, so an ordinary CI or pull-request run tests and
packages the solution without provisioning Azure resources. A deployment happens only when a
reviewer deliberately selects a path and the required service connection, protected
Environment, approval, and agent controls are present.

### Lightweight interview demo

Set `deployDemo=true` on a manual `main` run to deploy a public, synthetic API slice to Azure
Container Apps. It uses Basic ACR, Consumption Container Apps with zero-to-one replicas, capped
Log Analytics, managed-identity image pull, ephemeral SQLite, and Swagger. It does not provision
Databricks, PostgreSQL, Event Hubs, ADLS, private networking, or a private agent.

Create a workload-identity service connection and protected Environment both named
`txhub-demo`, plus the pre-created `rg-txhub-demo` resource group. The exact least-privilege
roles, service-connection and Environment checks, one-time provider setup, deployment steps,
demo narrative, evidence, and deletion command are in the
[interview demo runbook](docs/interview-demo.md). Development authentication is
intentional for this public read-only synthetic-data slice; delete the resource group after the
interview. This is not a production security profile.

`demoLocation` defaults to `southafricanorth`, which passed the portfolio subscription's Azure
deployment preflight. Validate that region for the target subscription before a run and override
the queue-time value when an approved alternative is required.

Create these resources with the exact names used by the YAML:

| Azure DevOps resource | Required names |
|---|---|
| Variable groups | `txhub-dev`, `txhub-prod` |
| Workload-identity ARM service connections | `txhub-dev-plan`, `txhub-dev-apply`, `txhub-prod-plan`, `txhub-prod-apply` |
| Protected Environments | `txhub-dev-foundation`, `txhub-dev-release`, `txhub-prod-foundation`, `txhub-prod-release` |
| Private Linux agent pools | `txhub-dev-private-agents`, `txhub-prod-private-agents` |

Each variable group must provide `AZURE_SUBSCRIPTION_ID`, `ADMINISTRATOR_OBJECT_ID`,
`DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID`, `POSTGRES_ADMIN_PASSWORD`,
`TF_BACKEND_RESOURCE_GROUP`, `TF_BACKEND_STORAGE_ACCOUNT`, and `TF_BACKEND_CONTAINER`.
`POSTGRES_ADMIN_PASSWORD` is secret and must be at least 16 characters; prefer a Key
Vault-linked variable group. `ADMINISTRATOR_OBJECT_ID` is the Entra object ID that receives Key
Vault bootstrap administration, normally the environment apply service principal or an
approved deployment-admin group that includes it.

Each private pool must use Linux agents advertising
`txhubToolchain=2026.07.20`; development agents need `10.42.0.0/20` routing/private DNS and
production agents need the equivalent `10.52.0.0/20` path.

The full, exact setup—including state access, service-connection permissions, Environment
checks, private-agent networking/tools, and safe first-run order—is in the
[Azure DevOps setup guide](docs/azure-devops-setup.md).

### Deployment controls and flow

| Queue-time parameters | Result |
|---|---|
| all `false` | Validate/build/package only; no deployment |
| `deployDemo=true`, `demoLocation=<eligible-region>` | Deploy and verify the disposable public synthetic API demo |
| `deployDevelopment=true` | Plan, approve, migrate, deploy, bundle-deploy, and verify `dev` |
| `deployProduction=true` | Deploy/verify `dev`, then promote the same release candidate through gated `prod` |

For each enabled environment, the pipeline:

1. creates and publishes a checksum/source-commit-bound foundation plan;
2. applies that exact plan behind the `-foundation` Environment gate;
3. validates the bundle live against the provisioned workspace;
4. behind the `-release` Environment gate, loads the build-once image, pushes it to the
   environment ACR, and records its digest;
5. creates a second reviewed plan with that immutable digest;
6. on the environment-specific private agent, runs the backward-compatible Alembic and
   serving-schema/role migrations before applying the exact release plan and shifting the
   single-revision Container App to the new image, then deploys the validated Databricks bundle;
7. verifies API readiness, unauthenticated access denial, digest shape, and exact equality
   between the live ARM image and Terraform's recorded image.

Terraform uses independent state keys `txhub-dev.tfstate` and `txhub-prod.tfstate`. The current
pipeline otherwise uses Terraform defaults, including `southafricanorth`, development
`10.42.0.0/20`, and production `10.52.0.0/20`; expose additional reviewed variables in YAML
before using a different landing-zone configuration. Production stages also require a
non-PR `main` build at runtime, in addition to the production Environment's Branch control.

## Databricks bootstrap and first canary

Terraform assumes the Azure subscription, Entra groups, Databricks account, regional Unity
Catalog metastore, and secure remote Terraform-state account already exist. It creates the
workspace, catalog, schemas, external location, storage credential, landing/driver Volumes, and
runtime grants. The deployment pipeline then deploys—not runs—the bundle with the configured
`DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID` as its run identity.

Before the first projection run:

1. Verify private DNS/connectivity from Databricks compute to PostgreSQL.
2. Apply the API Alembic migration and `databricks/sql/postgres_serving_schema.sql` (the Azure
   pipeline performs both during release deployment).
3. Upload an approved PostgreSQL JDBC JAR to the `jdbc_drivers` managed Volume.
4. Render and execute `databricks/sql/create_jdbc_connection.sql.tmpl` as a metastore
   administrator, using a Databricks secret backed by the generated `txhub_publisher`
   credential and the environment-isolated name `txhub_dev_postgres_jdbc` or
   `txhub_prod_postgres_jdbc`.
5. Render the publisher grant template and grant the runtime identity only `USE CONNECTION`
   plus the narrow serving ingest-view rights.
6. Validate alerts and run a bounded canary before enabling recurrence.

```bash
cd databricks
export DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID="<application-id>"
databricks bundle validate -t dev \
  --var="runtime_service_principal_name=${DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID}"
databricks bundle deploy -t dev \
  --var="runtime_service_principal_name=${DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID}"
databricks bundle run -t dev refresh_and_publish \
  --var="runtime_service_principal_name=${DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID}" # canary only
```

The `02:15 Africa/Johannesburg` job schedule is intentionally `PAUSED` in both targets. Do not
unpause production until the JDBC connection, grants, private network, alerts, reconciliation,
and canary have passed. The governed JDBC write path requires Databricks Runtime 18.1 or later
and is currently a preview feature; the design keeps it an optional, rebuildable projection.

## Security posture

- Staging/production configuration refuses development authentication. Entra access tokens are
  revalidated inside the API even when an API gateway is added.
- Customer data is constrained by the token's `customer_id`/`customer_ids` entitlement unless
  the caller has the explicitly privileged `Transactions.Read.All` application role.
- CI uses Azure workload identity federation and short-lived Azure CLI/Databricks credentials;
  no Databricks personal access token or client secret is required by the pipeline.
- Lakeflow runs as the environment runtime service principal rather than the bundle deployer;
  Terraform grants that identity only the catalog, schema, and Volume privileges it needs.
- The Container App receives a read-only `txhub_api` database URL. Alembic uses the privileged
  migration URL only inside the gated release step, while Databricks writes through the narrow
  `txhub_publisher` ingest-view grants.
- Images run non-root, migrations are explicit, runtime configuration is externalized, plans
  are integrity-checked, API build and migration dependencies are hash-locked, the Python base
  is digest-pinned, and the API emits no-store/security/correlation headers.
- CI smoke-tests the build-once image with PostgreSQL, blocks unapproved HIGH/CRITICAL image and
  source-tree dependency findings, scans secrets and infrastructure configuration, and emits an
  SPDX SBOM plus a vulnerability report.
- VNet-injected Databricks compute has no public cluster IPs; PostgreSQL is privately delegated;
  the Container Apps environment uses an internal load balancer/wildcard private DNS; and
  managed identity is used for ADLS and ACR access.
- The [threat model](docs/threat-model.md) documents assets, trust boundaries, abuse cases,
  residual risks, and required verification.

## Known limitations and production gates

This is an executable assessment and deployable application foundation—not a claim that an
enterprise landing zone has already been deployed or certified.

- The implemented ingestion path is file-based. Event Hubs is provisioned but has no producer
  or pipeline adapter in this repository.
- API Management/WAF, private endpoints/DNS for the remaining shared data planes, controlled
  egress, central policy/SIEM, and a recovery-region stack belong to the production landing-zone
  integration and are not created by this Terraform root.
- ADLS, Event Hubs, Key Vault, and ACR public endpoints remain enabled in the sample foundation.
  Disable them only after private DNS, hosted/private agent placement, and runtime dependencies
  are proven.
- The bootstrap PostgreSQL password enters Terraform plan/state and is therefore sensitive.
  Protect state/plan artifacts, rotate it, and move application access to Entra authentication
  where the chosen database design supports it.
- `.trivyignore.yaml` contains one reviewed, time-bounded base-image exception for
  [`CVE-2026-12087`](https://security-tracker.debian.org/tracker/CVE-2026-12087), which Debian
  Bookworm had not fixed on 2026-07-20. It expires on 2026-08-20; the pipeline will then fail
  until the image is rebased or the exception is explicitly re-reviewed.
- The same file records two path-scoped, time-bounded assessment-foundation exceptions for
  `AZU-0012` (ADLS network default) and `AZU-0013` (Key Vault network default). Both expire on
  2026-08-20. They document—not conceal—the intentional public bootstrap paths and must be
  replaced by private endpoints/DNS and network-approved agents before production promotion.
- Checkov reports the broader enterprise-policy backlog without failing the assessment build;
  the Trivy HIGH/CRITICAL dependency, image, secret, and misconfiguration scan is the enforced
  policy gate. Production promotion still requires disposition of every applicable Checkov
  finding under the target organization's landing-zone policy.
- The PostgreSQL publisher currently performs full, idempotent upserts. It writes the freshness
  watermark last so a failed data write cannot appear fresh, but the detail and aggregate writes
  are not one database transaction. It also does not yet publish Delta CDF tombstones, so
  partial failures, deletes, and reclassifications require controlled reconciliation/rebuild.
  This is one reason the recurring job remains paused until the target workflow is validated.
- Cloud integration, load, failover, restore, and penetration tests require a real target
  subscription/workspace and remain release evidence to collect there.
- Standalone SAST and organization-specific license-policy tooling are not included in this
  assessment repository; add the enterprise-approved scanners before production promotion.

See the [deployment guide](docs/deployment-guide.md),
[operational runbook](docs/operational-runbook.md), and
[cost/resilience analysis](docs/cost-resilience.md) for the remaining gates.

## AWS portability

The canonical transaction contract, pure transformation rules/tests, Spark/Delta model, OCI
API image, OpenAPI surface, and observability conventions are intentional portability seams.
Cloud identity, streaming semantics, networking, storage credentials, and resilience must be
redesigned rather than mechanically renamed. The staged Azure-to-AWS approach and service
mapping are documented in [docs/aws-portability.md](docs/aws-portability.md).

## Repository layout

```text
.
|-- azure-pipelines.yml                  # Azure Pipelines entry point
|-- .azuredevops/templates/              # Gated environment promotion template
|-- compose.yaml                         # Local PostgreSQL + migration + API
|-- Dockerfile                           # Runnable non-root API image
|-- services/query-api/                  # FastAPI, SQLAlchemy, Alembic, tests
|-- databricks/                          # Lakeflow code, bundle, JDBC projection SQL
|-- tests/pipeline/                      # Pure transformation and asset-contract tests
|-- infrastructure/bicep/demo/           # Disposable public interview API slice
|-- infrastructure/terraform/azure/      # Azure and Unity Catalog IaC
|-- sample-data/                         # Synthetic JSONL and CSV fixtures
|-- scripts/                             # Data/schema helpers and pinned tool installers
`-- docs/                                # Architecture, ADRs, security, ops, deployment
```

Start with the [documentation index](docs/README.md) for the design and operational narrative.
