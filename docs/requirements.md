# Requirements and quality attributes

## Product outcome

Provide a trusted, explainable view of customer transactions across multiple source systems. The platform must accept inconsistent source formats, preserve provenance, categorize transactions, calculate aggregates, and serve authorized API and analytical consumers without concealing data quality or freshness.

## Actors

| Actor | Need |
|---|---|
| Customer-facing application | Retrieve only the authenticated customer's transactions and aggregates. |
| Operations engineer | See source lag, pipeline status, rejected records, and replay progress without viewing unnecessary customer data. |
| Data analyst | Query governed Gold datasets and understand lineage and freshness. |
| Data steward | Manage categorization rules, classifications, access grants, retention, and quality thresholds. |
| Source system | Submit events or files safely, retrying without double counting. |
| Platform engineer | Deploy, observe, scale, recover, and audit the platform through automation. |

## Functional requirements

| ID | Requirement | Acceptance evidence |
|---|---|---|
| FR-01 | Ingest at least two independently shaped mock sources through adapter boundaries. | Contract tests and a run showing both source IDs in bronze and silver. |
| FR-02 | Support event and file ingestion patterns without changing the canonical downstream contract. | Event and batch fixtures yield equivalent canonical records. |
| FR-03 | Preserve raw payload, source identity, offset/path, timestamps, payload hash, and correlation ID. | A silver record can be traced to a bronze record and source fixture. |
| FR-04 | Validate required fields, types, currency, direction, and timestamps. | Invalid fixtures appear in quarantine with stable reason codes. |
| FR-05 | Prevent retries or duplicate source records from double-counting aggregates. | Replaying the same input leaves canonical and aggregate counts unchanged. |
| FR-06 | Apply effective-dated, prioritized categorization rules with an explicit default category. | Tests cover precedence, validity windows, conflicts, and unmatched records. |
| FR-07 | Record the rule-set and processing version used for each classification. | API/data record can explain its assigned category. |
| FR-08 | Produce customer, category, merchant, and period aggregates. | Reconciliation tests match independently calculated fixtures. |
| FR-09 | Expose versioned, filtered, bounded page-paginated read APIs. | OpenAPI contract and positive/negative API tests. |
| FR-10 | Enforce caller and object-level authorization. | A caller cannot retrieve a different customer's records, even with a guessed ID. |
| FR-11 | Report data freshness and partial/stale state. | Each aggregate/category response includes `freshness.as_of`, `data_from`, `data_to`, `is_stale`, and `threshold_seconds`; stale and empty-result tests pass. |
| FR-12 | Allow bounded replay from retained raw data without stopping normal ingestion. | Runbook exercise reprocesses a date/source slice into a shadow target and promotes it. |
| FR-13 | Provide health, operational metrics, structured logs, audit events, and actionable alerts. | Release evidence includes dashboards/queries and a synthetic alert test. |
| FR-14 | Support safe correction and reprocessing of quarantined records. | Corrected fixture is reprocessed with lineage to the original rejection. |
| FR-15 | Build and run locally using documented Docker commands. | Clean-machine verification executes build, migrations, seed, API, and tests. |

## Non-functional requirements

These are proposed service objectives for the reference workload, not vendor guarantees. Product and platform owners must confirm the measurement window, exclusions, traffic model, and commercial service tiers before production sign-off.

| Attribute | Proposed objective | Measurement / design response |
|---|---|---|
| API availability | 99.9% successful service availability per calendar month for read endpoints | External synthetic check; exclude agreed maintenance only. Multi-replica API and zone-aware profile where supported. |
| API latency | Projection-backed reads: p95 ≤ 500 ms and p99 ≤ 1.5 s at the agreed concurrency; analytical endpoints have a separately published envelope | Load test from APIM edge through dependency; never infer from unit tests. |
| Streaming freshness | p95 Gold freshness ≤ 5 minutes during normal operation | `now - max(source_event_time)` and `now - max(processed_at)` tracked separately. |
| File freshness | Accepted file represented in Gold within 15 minutes of detection for reference-sized files | Synthetic file and end-to-end pipeline timestamps. |
| Data correctness | No known double counting; 100% fixture reconciliation; rejected ratio visible | Idempotency/replay tests, reconciliation queries, quality expectations. |
| Capacity | Sustain a documented baseline and 3× burst for 15 minutes without breaching freshness SLO | Partition-skew-aware load test; baseline is established from measured deployment, not hard-coded here. |
| Durability / RPO | Provisional regional-disaster RPO ≤ 15 minutes for accepted inputs | Requires selected Event Hubs/ADLS redundancy, capture/producer replay, database backup, and tested failover design. |
| Recovery / RTO | Provisional regional-disaster RTO ≤ 4 hours; single deployment rollback ≤ 30 minutes | Timed game day and release rollback exercise. |
| Security | No critical/high exploitable findings at release; least privilege and private data paths in production profile | SAST/SCA/image/IaC scans, threat-model review, access review, network verification. |
| Privacy | PII minimized, classified, masked in non-production, and absent from logs | Automated log assertions, catalog tags/policies, data-owner review. |
| Operability | High-severity alerts include owner, impact, dashboard, and runbook | Alert lint/review and quarterly incident drill. |
| Portability | Business contracts and transformation tests run without Azure control-plane dependencies | Hexagonal adapters, Delta/open formats, local Docker profile, AWS mapping. |
| Maintainability | Backward-compatible API/contract policy and automated quality gates | Semantic versioning, contract tests, migration tests, ADRs. |

## Data quality rules

| Rule | Action |
|---|---|
| Required identifiers, amount, currency, direction, and transaction timestamp are present | Quarantine if absent. |
| Amount parses as bounded decimal; currency is supported | Quarantine malformed value; unsupported currency may be retained but excluded from converted totals. |
| Timestamp is within an agreed plausibility range | Quarantine impossible values; allow late-but-valid records. |
| Source identity is unique | Keep one canonical row according to deterministic precedence; emit duplicate metric. |
| Rule match is deterministic | Select highest priority, then most specific, then stable rule ID; reject ambiguous authoring at publication time. |
| Aggregate equals eligible canonical detail | Block promotion of the affected partition if reconciliation tolerance is exceeded. |
| Referential customer mapping exists | Quarantine or route to an `unmapped` workflow; never attach to a guessed customer. |

## Security and compliance requirements

- Classify raw payloads and all identifiers before onboarding a source; assume financial transaction data is sensitive.
- Encrypt in transit and at rest using platform capabilities; define customer-managed key requirements only if policy requires them and operations can support their lifecycle.
- Use Entra groups and workload identities, short-lived tokens, least privilege, separation of duties, and periodic access review.
- Prohibit production data in development and test. Use synthetic or approved masked datasets.
- Deny public data-plane access in the production profile only after private DNS, build agents, operational access, and service dependencies have been proven.
- Record administrative, authentication, data-access, rule-publication, replay, and deployment activity. Protect audit data as sensitive.
- Define retention and deletion by data class and jurisdiction. A lake retention setting is not itself proof of legal compliance.
- Do not expose source payloads, stack traces, object-store paths, secrets, or cross-customer identifiers in API errors.

## Resilience requirements

- All consumers tolerate redelivery and resume from durable checkpoints.
- A poison record cannot stop an entire partition indefinitely; it is quarantined after bounded attempts with an alert and correlation metadata.
- Backpressure must be observable. Autoscaling is bounded to protect downstream systems and cost.
- Reprocessing uses an isolated checkpoint and target, validates reconciliation, and promotes atomically or by controlled partition replacement.
- The serving projection can be rebuilt from Gold. Database backups cover operational metadata that cannot be derived.
- Region recovery has a documented data authority, DNS/routing plan, storage/event recovery mechanism, and a decision on active/passive versus redeploy-and-replay.

## Constraints and assumptions

- Inputs are mock data for the assessment; security controls demonstrate production intent but do not certify a compliance regime.
- Azure and Databricks features, SKUs, quotas, networking modes, and regional availability must be checked at deployment time.
- Event Hubs partition count and retention are workload decisions. They must be derived from measured throughput, key distribution, recovery window, and cost.
- Databricks SQL is the analytical source. PostgreSQL is an optional low-latency projection and the local Docker path.
- The solution is a modular data platform, not a collection of microservices. New deployables require an independent scaling, security, or lifecycle reason.

## Definition of done

A production promotion is ready when the Docker quick start succeeds on a clean machine; API and event contracts are published; unit, integration, contract, data-quality, security, and smoke tests pass; IaC plan is reviewed; no secrets are committed; observability and alerts are demonstrated; restore/replay and rollback procedures have evidence; architecture diagrams and ADRs match the implementation; and known production-profile gaps are explicit rather than represented as completed controls. The no-deploy pipeline artifact is a release candidate for environment validation, not evidence that these production gates have already passed.
