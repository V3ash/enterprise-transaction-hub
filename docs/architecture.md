# Architecture overview

## Purpose and scope

The Enterprise Transaction Hub ingests customer transactions from heterogeneous mock providers, normalizes them into a canonical contract, removes duplicates, categorizes them, calculates customer and merchant aggregates, and exposes governed results through an API and analytical SQL.

The design optimizes for integration engineering rather than a single happy-path ETL job. It preserves the source payload, makes processing replayable, versions both contracts and categorization rules, and separates the analytical system of record from the low-latency serving projection.

Out of scope for the reference implementation are payment initiation, core-banking ledger posting, real customer PII, card authorization, a production identity tenant, and a multi-region active-active write topology.

## Logical architecture

```mermaid
flowchart LR
    subgraph Sources["External trust boundary"]
        REST["Mock REST providers"]
        FILE["CSV / JSON drops"]
        PRODUCER["Event producers"]
    end

    subgraph Ingress["Azure integration boundary"]
        ADAPTER["Source adapters\nContainer Apps job"]
        EH["Azure Event Hubs\npartition key: customer_id"]
        LAND["ADLS Gen2 landing\nimmutable source files"]
        QUAR["ADLS quarantine"]
    end

    subgraph Lakehouse["Azure Databricks data boundary"]
        LF["Lakeflow Jobs /\nDeclarative Pipelines"]
        BRONZE["Bronze Delta\nraw + metadata"]
        SILVER["Silver Delta\ncanonical + deduplicated"]
        GOLD["Gold Delta\naggregates"]
        UC["Unity Catalog\nRBAC, lineage, audit"]
        SQL["Databricks SQL\nanalytical serving"]
    end

    subgraph Online["API serving boundary"]
        PROJ["Optional projection job"]
        PG["PostgreSQL read model"]
        API["Transaction API\nAzure Container Apps"]
        APIM["Azure API Management"]
        CLIENT["Entra-authenticated clients"]
    end

    subgraph Controls["Cross-cutting controls"]
        ENTRA["Microsoft Entra ID\nworkload identities"]
        KV["Azure Key Vault"]
        PL["Private Link + private DNS"]
        MON["Azure Monitor / Log Analytics"]
        AZDO["Azure Repos + Azure Pipelines\nreview, build, promote"]
    end

    REST --> ADAPTER
    FILE --> LAND
    PRODUCER --> EH
    ADAPTER --> EH
    EH --> LF
    EH -. "optional Capture" .-> LAND
    LAND --> LF
    LF --> BRONZE --> SILVER --> GOLD
    LF --> QUAR
    UC --- BRONZE
    UC --- SILVER
    UC --- GOLD
    GOLD --> SQL
    GOLD --> PROJ --> PG
    PG --> API
    SQL -. "analyst / fallback adapter" .-> API
    CLIENT --> APIM --> API
    ENTRA --- APIM
    ENTRA --- API
    ENTRA --- UC
    KV --- ADAPTER
    KV --- API
    PL --- Ingress
    PL --- Lakehouse
    PL --- Online
    MON --- Ingress
    MON --- Lakehouse
    MON --- Online
    AZDO -. "Terraform + bundle + image digest" .-> Ingress
    AZDO -. "Terraform + bundle + image digest" .-> Lakehouse
    AZDO -. "Terraform + image digest" .-> Online
```

### Implemented path versus target path

The repository's runnable Databricks path ingests two mock file contracts—JSON Lines and CSV—from Unity Catalog Volume locations with Auto Loader, then runs the bronze/silver/Gold flow. Terraform creates an Event Hubs namespace, hub, and consumer group as an integration foundation, but the repository does not claim to wire an event producer or Event Hubs streaming source into the bundle. The Event Hubs/source-adapter branch in the diagram is the production reference path to implement and test when a real event source is onboarded; the file branch is the assessment's executable multi-source path.

## Runtime data flow

1. A source adapter polls a mock provider incrementally using a persisted checkpoint, or a producer publishes an event. Batch files arrive in an immutable ADLS landing prefix.
2. The adapter wraps source data in a versioned envelope and publishes to Event Hubs. `customer_id` is the preferred partition key so per-customer order is retained within a partition; no global ordering is assumed.
3. Lakeflow orchestration runs streaming or scheduled ingestion. The bronze table records the envelope, raw payload, source offset/path, ingestion timestamp, and payload hash before business transformation.
4. Silver processing validates the schema, normalizes money and timestamps, tokenizes or masks sensitive identifiers, and deduplicates on `(source_system, source_transaction_id)`. Invalid records move to quarantine with a machine-readable reason; they are not silently discarded.
5. Categorization joins each transaction to an effective-dated rule set. The result records `rule_set_version`, matched rule, confidence, and processing version so reclassification is explainable.
6. Gold tables calculate customer, merchant, category, and period summaries. Delta tables in Unity Catalog are the analytical system of record.
7. An optional Lakeflow job projects API-shaped aggregate snapshots into PostgreSQL. The projection is rebuildable from Gold and therefore is not a second system of record. The local Docker profile uses this path.
8. API Management validates the caller token and applies quotas; the Container Apps API enforces object-level authorization, pagination, and request correlation before reading the projection. Analytical consumers query governed Gold objects through Databricks SQL.

## Canonical event contract

The envelope is intentionally cloud-neutral and uses additive schema evolution.

```json
{
  "event_id": "01J...",
  "event_type": "transaction.observed",
  "schema_version": 1,
  "occurred_at": "2026-07-20T05:29:11Z",
  "ingested_at": "2026-07-20T05:29:13Z",
  "source_system": "mock-bank-a",
  "source_transaction_id": "A-73921",
  "correlation_id": "01J...",
  "customer_id": "cust_7f...",
  "payload": {
    "amount": "125.40",
    "currency": "ZAR",
    "direction": "DEBIT",
    "merchant_description": "EXAMPLE STORE",
    "transaction_at": "2026-07-20T05:15:00Z"
  }
}
```

Contract rules:

- Money uses a decimal string plus ISO 4217 currency; binary floating point is prohibited.
- Timestamps are ISO 8601 UTC. The original source timezone/value may be retained in bronze metadata.
- `source_transaction_id` is stable within a source. If unavailable, the adapter creates a deterministic fingerprint and declares that weaker identity strategy in source metadata.
- Unknown additive fields are preserved. Breaking changes require a new `schema_version` and a compatible migration window.
- Producers may retry. Consumers provide effectively-once business results through idempotent writes and deduplication; the transport itself is not described as exactly-once.

## Lakehouse model

| Layer | Principal objects | Contract |
|---|---|---|
| Landing | Immutable source files and optional Event Hubs Capture output | Source fidelity, restricted access, retention policy |
| Bronze | `transaction_events_raw`, `ingestion_audit` | Append-oriented raw payload and provenance |
| Silver | `transactions`, `transaction_rejections`, `categorization_rules` | Typed, canonical, deduplicated, quality-checked records |
| Gold | `gold_transactions`, `gold_transaction_duplicates`, `gold_customer_daily_spend`, `gold_account_daily_net_flow` | Deduplicated detail, duplicate audit, and API/analytics-ready aggregates |
| Serving | PostgreSQL aggregate snapshots | Disposable read model, idempotent upsert, rebuildable from Gold |

Recommended catalog isolation is one catalog per environment (`txhub_dev`, `txhub_test`, `txhub_prod`) with separate schemas for bronze, silver, gold, and operations. Production catalogs and storage credentials are bound only to the production workspace. Use managed Unity Catalog tables for curated Delta data; use external volumes/locations where external landing ownership or independent lifecycle is required.

## API boundary

The API exposes aggregated information, not unrestricted table access. The implemented versioned surface is:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/transactions` | Page-based transaction search with bounded `page_size`; filters include `customer_id`, category, source, currency, direction, amount, and UTC time range |
| `GET` | `/api/v1/transactions/{transaction_id}` | Canonical transaction detail or non-disclosing not-found response |
| `GET` | `/api/v1/transactions/summary?group_by=category\|source\|currency` | Currency-safe count, debit, credit, and net buckets over the same filters |
| `GET` | `/api/v1/transactions/categories` | Category names, counts, and last-transaction timestamps over the same filters |
| `GET` | `/api/v1/auth/me` | Redacted authenticated-principal context for integration diagnostics |
| `GET` | `/health/live`, `/health/ready` | Process and dependency health; not routed as public business APIs |

The API returns an opaque `X-Correlation-ID` and structured errors. It derives each caller's
customer allowlist from the configurable Entra `customer_ids` claim, with a `customer_id`
fallback. `Transactions.Read.All` grants explicitly privileged service/operator access; callers
without that role are constrained to their entitlements even when they omit the query filter.
An explicit unauthorized customer filter or detail lookup returns a non-enumerating `404`, while
a token with no customer entitlement fails closed with `403`. Local development defaults to an
unrestricted principal and supports `X-Dev-Customer-IDs` for negative authorization tests.

Summary and category responses include `freshness.as_of`, `data_from`, `data_to`, `is_stale`,
and `threshold_seconds`. In the deployed projection, `as_of` comes from the governed
`projection_status` watermark, which the publisher updates only after both detail and aggregate
writes succeed. Local/demo data without that status falls back to the latest record create time;
the range is always based on transaction event time. A successfully projected empty dataset has
a non-null watermark, null data bounds, and staleness calculated from that watermark. An empty
local/unpublished dataset with no watermark has null timestamps and `is_stale: true`.

PostgreSQL base schema and the `projection_status` watermark are versioned with Alembic. Production uses `alembic upgrade head` as an explicit deployment step with expand/migrate/contract compatibility; API startup schema creation is limited to local/test convenience. After the base migrations, the reviewed `databricks/sql/postgres_serving_schema.sql` creates narrow idempotent detail, aggregate, and status ingest views/triggers. The gated release step uses a migration-only administrator URL to provision separate `txhub_api` and `txhub_publisher` logins; the application receives read access only to `public.transactions` and `public.projection_status`, while the publisher receives read/insert access only to the serving ingest views.

## Identity, secrets, and network model

- Human access is federated from Microsoft Entra ID into Azure and Databricks groups. Privileges are granted to groups, not individuals.
- Workloads use managed identity or workload identity federation wherever the target supports Entra authentication. Long-lived client secrets are an exception with an owner and expiry.
- API Management validates Entra-issued tokens; the API repeats authorization and verifies customer/tenant scope. Gateway validation is not a substitute for application authorization.
- The Databricks access connector managed identity accesses approved ADLS containers through Unity Catalog storage credentials and external locations. Raw cloud paths are not handed to users.
- Key Vault stores residual runtime secrets such as mock-provider credentials. Applications retrieve them at runtime; values do not enter source control, images, or logs. The current Terraform bootstrap PostgreSQL password is a documented exception that makes plan/state sensitive; the production target moves application access to Entra authentication and minimizes state-held secrets.
- The production profile disables public data-plane access where service and SKU support permit, and uses Private Link/private endpoints plus controlled egress. For ADLS Gen2, configure both `dfs` and `blob` private endpoints because operations can require either endpoint.
- Private connectivity is a target-state choice that needs hub/spoke routing, DNS forwarding, build-agent access, and Databricks control-plane/serverless networking validated in the real landing zone. Creating a private endpoint alone does not disable a public endpoint.

## Observability

Telemetry carries `correlation_id`, `source_system`, `pipeline_run_id`, and deployment version without raw account identifiers or payloads.

| Signal | Examples | Destination |
|---|---|---|
| Metrics | ingress rate, consumer lag, rejected-record ratio, pipeline duration, Gold freshness, projection lag, API latency/error rate | Azure Monitor metrics / managed dashboards |
| Logs | adapter checkpoints, structured API logs, deployment events, sanitized failures | Log Analytics with environment-specific retention |
| Traces | APIM-to-API request path and dependency calls | Application Insights/OpenTelemetry path |
| Audit | Azure activity, Key Vault access, Unity Catalog access and administrative events | Native audit/system tables; export only after security review |
| Data quality | expectation pass/fail counts, duplicate rate, balance/reconciliation checks | Operations Delta tables and alerts |

Diagnostic settings and alert rules are infrastructure configuration, not evidence that every platform event is exported. Azure Databricks audit system tables provide broader coverage than Azure diagnostic categories for some events; access to either must be tightly controlled because audit records can contain sensitive metadata.

## Environment topology and responsibility

Development, test, and production use separate resource groups and Databricks workspaces; production should use a separate subscription when the enterprise landing zone supports it. Each environment has independent Event Hubs consumer groups, storage containers/accounts, catalogs, identities, Key Vault, monitoring scope, and API configuration. No lower environment can read production data.

| Component | Repository/local | Azure production profile |
|---|---|---|
| Input | Mock REST/files | Event Hubs and ADLS landing |
| Processing | Application pipeline/reference jobs | Lakeflow Jobs and Declarative Pipelines |
| Analytical store | Local test fixtures | Delta Lake governed by Unity Catalog |
| API store | PostgreSQL | Optional PostgreSQL projection; Databricks SQL remains analytical source |
| API runtime | Docker | Container Apps behind API Management |
| Identity | Development-only configuration | Entra ID, managed identities, least-privilege groups |
| Network | Host/Docker network | VNet integration, private endpoints, private DNS, controlled egress |
| Operations | Container logs and tests | Azure Monitor, Log Analytics, platform/system audit tables |

## Design invariants

1. Raw input is retained long enough to replay within the agreed recovery window.
2. A retry never creates a second logical transaction or double-counts an aggregate.
3. Every curated record is traceable to a source record and processing/rule version.
4. Quarantined data is visible, measurable, and recoverable after correction.
5. Serving projections may be deleted and rebuilt from governed Gold data.
6. No public API response exposes raw source payloads, secrets, internal paths, or cross-customer data.
7. Production configuration is promoted through reviewed automation; interactive portal changes are break-glass activity and must be reconciled back to code.

Azure Repos is the engineering source of truth. A multi-stage Azure Pipeline validates and plans Terraform, builds one immutable container/package artifact, deploys Databricks resources with Declarative Automation Bundles, and promotes the same artifacts through protected Azure DevOps Environments. Workload-identity Azure service connections provide short-lived Azure access; production apply/deploy stages consume reviewed artifacts only after environment approvals and checks. A public GitHub repository may mirror the sanitized submission, but it is not the production deployment authority.

## Key assumptions to validate before production

- Selected Azure region supports the chosen Databricks compute mode, Private Link pattern, Container Apps topology, zone redundancy, and required APIM tier.
- Expected event rate, peak burst, payload size, partition-key distribution, retention, and replay window have been load tested.
- Data classification, residency, retention, deletion, and legal-hold requirements have owners.
- RPO/RTO targets have been agreed with the business and tested, not inferred from individual service marketing commitments.
- The customer identity claim used by the API is authoritative and cannot be user-selected.
- PostgreSQL projection cost/latency is justified; otherwise the API adapter can use Databricks SQL with a correspondingly different latency and concurrency envelope.
