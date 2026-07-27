# Architecture decision records

These ADRs record the reference design. **Accepted** means accepted for this solution, not proof that the relevant Azure resource is currently deployed.

## ADR-001 — Use a canonical event envelope and source adapters

- **Status:** Accepted
- **Context:** Source systems differ in field names, transport, identifiers, timestamps, and retry behavior. Leaking those differences downstream couples every consumer to every source.
- **Decision:** Each adapter maps its source into a versioned, cloud-neutral envelope and preserves the untouched source payload in bronze. Transformation code depends on the canonical contract, not provider SDKs.
- **Consequences:** Onboarding a source requires an adapter and contract tests. There is some duplication between raw and canonical data, but source evolution, replay, and migration are isolated.

## ADR-002 — Use Event Hubs for events and ADLS Gen2 for file landing

- **Status:** Accepted
- **Context:** The platform needs burst absorption and independent producer/consumer lifecycles, while some sources remain file-based.
- **Decision:** Publish event-shaped input to Azure Event Hubs and land files immutably in ADLS Gen2. Use separate consumer groups per independent workload. Event Hubs Capture is optional for additional landing/replay requirements, not a substitute for consumer checkpoints or a universally enabled feature.
- **Consequences:** Partition-key selection, retention, quotas, and replay behavior become explicit operational concerns. The design avoids operating Kafka brokers and retains a clear file ingestion path. Kafka-compatible clients still require testing against Event Hubs semantics and limits.

## ADR-003 — Use Delta medallion layers governed by Unity Catalog

- **Status:** Accepted
- **Context:** Raw fidelity, canonical correctness, and consumer-facing aggregates have different lifecycle and access requirements.
- **Decision:** Use bronze, silver, and gold Delta tables. Govern curated objects through Unity Catalog; use managed identities and Unity Catalog storage credentials/external locations rather than embedding cloud credentials.
- **Consequences:** Storage and compute are decoupled, curated data is replayable, and permissions/lineage have a central control point. Teams must avoid path-based access that bypasses catalog governance and must manage small files, retention, optimization, and catalog privilege design.

## ADR-004 — Use Lakeflow for orchestration and declarative data processing

- **Status:** Accepted
- **Context:** The solution needs observable dependencies, retries, quality gates, incremental processing, and a consistent promotion model.
- **Decision:** Use Lakeflow Jobs to orchestrate ingestion, projection, reconciliation, and maintenance, and Lakeflow Spark Declarative Pipelines where streaming tables/materialized views and expectations fit. Keep transformation logic testable outside notebooks and deploy jobs/pipelines as versioned source with Databricks Declarative Automation Bundles.
- **Consequences:** Azure Databricks is the primary runtime, yielding strong platform integration at the cost of some control-plane coupling. Business contracts and transformation libraries remain portable; pipeline configuration is isolated behind deployment adapters.

## ADR-005 — Promise idempotent outcomes, not exactly-once transport

- **Status:** Accepted
- **Context:** Producers, Event Hubs consumers, file discovery, jobs, and external projections can all retry. An end-to-end exactly-once claim is fragile across these boundaries.
- **Decision:** Treat delivery as at-least-once. Deduplicate with stable source identity, use checkpointed incremental reads, deterministic Delta merges/aggregations, and idempotent projection upserts. Track every replay.
- **Consequences:** Retries are safe and semantics are honest. Stable keys, checkpoint protection, and replay testing are mandatory. A source without stable identifiers receives a documented fingerprint strategy with known collision risk.

## ADR-006 — Version categorization rules as data

- **Status:** Accepted
- **Context:** Categories change over time and must be explainable. Rules embedded only in application code make historical results and business approval difficult to audit.
- **Decision:** Store immutable, effective-dated rule-set versions in governed tables. Publish only after conflict validation and approval. Record the rule-set version and matched rule on each categorized transaction.
- **Consequences:** Classification is reproducible and reclassification can be run deliberately. A rule-authoring workflow and precedence policy are required; rule changes are data releases with tests, not casual table edits.

## ADR-007 — Separate analytical truth from the API projection

- **Status:** Accepted
- **Context:** Databricks SQL is appropriate for analytical access, while predictable sub-second customer API reads can justify a purpose-built serving model.
- **Decision:** Gold Delta tables are authoritative. Databricks SQL serves analysts and can back lower-volume analytical API operations. An optional Lakeflow job projects API-shaped snapshots into PostgreSQL for low-latency reads; the repository's Docker profile uses PostgreSQL.
- **Consequences:** The API can meet a tighter latency envelope without making PostgreSQL another source of truth. Projection lag and reconciliation must be monitored, and the projection must be rebuildable. Deployments that do not need the latency can omit PostgreSQL and accept the measured Databricks SQL envelope.

## ADR-008 — Put the API behind API Management and retain authorization in the app

- **Status:** Accepted
- **Context:** External consumers need a stable gateway for authentication, quotas, versioning, and policy, but object-level customer authorization depends on domain context.
- **Decision:** API Management validates Entra tokens, applies rate limits/quotas and correlation policy, and routes to a Container Apps API. The API validates claims again and enforces tenant/customer scope for every query.
- **Consequences:** Gateway and application controls are defense in depth. Policy configuration is versioned and tested. A compromised or misconfigured gateway alone cannot authorize cross-customer reads.

## ADR-009 — Prefer workload identities and private connectivity

- **Status:** Accepted for the production profile
- **Context:** Static credentials and public data planes expand compromise and exfiltration paths.
- **Decision:** Use managed identity or workload identity federation where supported, Key Vault only for residual secrets, private endpoints/Private Link with private DNS, and explicit egress. Disable public network access only after dependency and recovery validation.
- **Consequences:** Secret rotation load is reduced and network exposure narrows. DNS, CI runners, operators, service-specific private-link modes, and break-glass access become important platform dependencies. The local profile intentionally does not emulate the full private network.

## ADR-010 — Isolate environments and promote immutable artifacts

- **Status:** Accepted
- **Context:** Shared data planes create privilege leakage and make promotion irreproducible.
- **Decision:** Use separate resource boundaries, workspaces, catalogs, identities, state, and data for development, test, and production. Azure Repos is the engineering source of truth. A multi-stage Azure Pipeline builds once and promotes pinned container digests, package versions, Declarative Automation Bundle definitions, and Terraform modules with environment configuration outside the artifact. Azure DevOps Environments and resource checks protect production; apply uses the reviewed Terraform plan artifact.
- **Consequences:** Additional cloud resources cost more, but blast radius and evidence improve. Azure service connections use workload identity and are authorized per pipeline; Key Vault-backed variable groups hold residual deployment secrets. Emergency portal changes are detected as drift and reconciled to code. A public GitHub repository is only a sanitized submission mirror.

## ADR-011 — Keep cloud seams replaceable, not lowest-common-denominator

- **Status:** Accepted
- **Context:** AWS is a future target, but avoiding valuable Azure capabilities today would weaken security and operability.
- **Decision:** Isolate identity, event transport, object storage, secrets, monitoring, and deployment behind adapters/IaC modules. Use portable contracts, Spark logic, SQL, Delta, containers, and OpenTelemetry while allowing Azure-native control-plane features.
- **Consequences:** Moving clouds is a planned platform migration, not a configuration toggle. Core data logic and contracts transfer; networking, IAM, observability, DR, and managed-service behavior require redesign and retesting.

## ADR-012 — Start with one region and a tested warm-recovery plan

- **Status:** Proposed pending business RPO/RTO and cost approval
- **Context:** Active-active ingestion and lakehouse processing across regions adds conflict resolution, duplicate handling, network, catalog, and operating complexity.
- **Decision:** Run one active region and maintain infrastructure definitions, protected data, artifacts, and procedures for a second region. Select Azure redundancy and Event Hubs recovery options only after verifying service behavior against the agreed RPO/RTO. Exercise redeploy, restore/replay, validation, and cutover.
- **Consequences:** Normal operations stay simpler and less expensive. Regional recovery is not instantaneous and must be measured. If the business later requires near-zero RTO/RPO, revisit this ADR with an explicit global identity, event authority, catalog, and write-conflict design.
