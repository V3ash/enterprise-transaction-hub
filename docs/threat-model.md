# Threat model

## Method and scope

This is a design-time STRIDE review of the ingestion, lakehouse, serving, administration, and CI/CD paths. It is not a penetration-test report or a compliance certification. Reassess it when a new source, API consumer, data class, network path, identity provider, region, or material platform feature is introduced.

### Protected assets

1. Transaction amounts, descriptions, timestamps, identifiers, and derived spending behavior.
2. Customer-to-identity mappings and authorization claims.
3. Raw source payloads, curated Delta tables, checkpoints, quarantine, and PostgreSQL projections.
4. Categorization rules, code, container images, Terraform state, and deployment artifacts.
5. Entra identities, managed identities, tokens, residual secrets, keys, and certificates.
6. Lineage, audit records, telemetry, and incident evidence.
7. Availability, integrity, freshness, and recoverability of the aggregation service.

### Security objectives

- A caller can access only the customers and operations permitted by authoritative claims.
- A source can submit only to its approved ingress path and cannot impersonate another source.
- A retry, replay, malformed payload, or poisoned file cannot corrupt or double-count governed results.
- Administrators cannot silently change code, rules, grants, or infrastructure without attributable evidence.
- Exfiltration paths are minimized, monitored, and bounded by identity and network policy.
- Recovery does not reintroduce compromised credentials or unvalidated data.

## Trust boundaries

```mermaid
flowchart LR
    U["API client"] -->|"Untrusted HTTPS + Entra token"| G["API Management"]
    S["Source systems"] -->|"Untrusted events/files/API"| I["Event Hubs / ADLS landing"]
    G -->|"Private service path"| A["Container Apps API"]
    I -->|"Private data path"| D["Databricks processing"]
    D -->|"Governed writes"| L["Unity Catalog + Delta"]
    L -->|"Projection"| P["PostgreSQL read model"]
    A -->|"Scoped read"| P
    O["Operators / CI"] -->|"Federated privileged access"| C["Azure + Databricks control planes"]
    C --> G
    C --> I
    C --> D
    C --> A
```

Input remains untrusted after crossing the Event Hubs or storage boundary. Private networking reduces exposure but does not establish application identity or data validity.

## Threat register

| ID / STRIDE | Scenario and impact | Preventive controls | Detection / response | Residual risk |
|---|---|---|---|---|
| T01 Spoofing | Producer impersonates a trusted source and injects transactions. | Per-workload managed identity or scoped credentials; separate send/listen roles; source ID derived from authenticated adapter configuration, not payload; disable anonymous/public writes. | Authentication failures, unexpected producer/source combination, rate anomaly; revoke identity and quarantine time range. | Compromised authorized producer can still send plausible data; reconciliation with source totals is required. |
| T02 Spoofing | Caller changes `customer_id` to read another customer's data. | APIM token validation plus application authorization; authoritative customer/tenant claim; parameterized queries; deny by default. | Audit denied object-access attempts and anomalous enumeration; incident review. | Incorrect upstream identity mapping can grant wrong scope; mapping governance remains critical. |
| T03 Tampering | Event/file is altered in transit or at rest. | TLS; storage RBAC; immutable/write-once controls where policy requires; payload hash and source provenance; private endpoints. | Hash/reconciliation mismatch, storage activity alerts; isolate and replay from trusted copy. | An authorized source may originate false data; platform cannot prove business truth alone. |
| T04 Tampering | Duplicate/replayed input inflates aggregates. | Stable idempotency key, deterministic deduplication, checkpointing, merge/upsert, replay isolation. | Duplicate-rate and aggregate reconciliation metrics. | Fingerprint-based IDs can collide where sources lack stable keys. |
| T05 Tampering | Unauthorized rule change manipulates categories. | Immutable rule-set versions, group-based publish permission, pull-request/approval path, separation of author and approver. | Rule publication audit, before/after impact report, category-distribution anomaly. | Colluding privileged users or incorrect approved rules require business reconciliation. |
| T06 Repudiation | Operator denies a replay, grant, deployment, or deletion. | Federated named identities, no shared admin accounts, Azure activity/Databricks audit logs, protected CI environments, change ticket and correlation ID. | Periodic audit review; preserve incident evidence under restricted retention. | Platform logs have service-specific coverage and can contain sensitive data; protect and correlate multiple sources. |
| T07 Information disclosure | Secrets appear in Git, images, Terraform output/state, notebooks, or logs. | Workload identity first; Key Vault for residual secrets; secret scanning; redaction; secure remote state; no secret outputs. | Repository and image scans, Key Vault access anomalies, log sampling; rotate/revoke and purge leaked artifact. | Third-party libraries or debug modes may log unexpected values; production logging tests are required. |
| T08 Information disclosure | Public endpoint or DNS error bypasses intended private path. | Explicitly disable public network access after private-path verification; private DNS and firewall policy as code; controlled egress. | External reachability tests, policy compliance, flow/DNS monitoring. | Some control-plane/service paths are service-specific; verify the selected Databricks networking mode and SKU. |
| T09 Information disclosure | Analyst bypasses Unity Catalog through direct storage paths. | No direct storage keys; Unity Catalog external locations/storage credentials; workspace bindings; least-privilege ADLS RBAC and ACLs. | Storage data-plane logs and Unity Catalog audit/access review. | Users with Azure storage privileges remain outside catalog enforcement; separate cloud and data-admin duties. |
| T10 Information disclosure | API error, health endpoint, or telemetry leaks PII/internal paths. | Response allowlists, generic errors, sanitized structured logging, private dependency health, correlation IDs instead of payloads. | Automated log/response assertions and DLP review. | Free-text merchant descriptions may contain personal data and need classification/redaction rules. |
| T11 Denial of service | Event burst, skewed partition key, or poison message causes backlog. | Capacity-tested partitioning, bounded payload size, quotas, autoscaling limits, retry budget, quarantine, backpressure. | Consumer lag, hot partition, throughput/throttling, oldest-event age alerts; scale or shed safely. | A single high-volume customer can create hot keys; key strategy may need revision after measurement. |
| T12 Denial of service | Expensive or unbounded API filters exhaust database/warehouse capacity. | APIM quotas, bounded page size/date ranges, query timeouts, indexes/materialized aggregates, separate analyst path. | Slow-query, saturation, latency, and 429/5xx alerts. | Page-number offsets can become expensive at depth; authorized high-cost usage still needs product quotas and capacity planning. |
| T13 Denial of service | Storage or audit growth creates cost/capacity incident. | Retention/lifecycle policy by data class, budget alerts, log sampling/tiers, checkpoint hygiene. | Cost anomaly, storage growth, small-file and log-volume dashboards. | Retention/legal hold may limit deletion; budget must reflect compliance choice. |
| T14 Elevation of privilege | Broad managed identity or service principal modifies data/control plane. | Separate identities per workload/environment; minimal data-plane roles; privileged identity management for humans; deny production access from lower environments. | Access reviews, role-assignment change alerts, identity sign-in anomalies. | Azure subscription owners remain highly privileged; landing-zone governance is required. |
| T15 Elevation of privilege | Malicious dependency/container or Azure Pipeline deploys compromised code. | Azure Repos branch policies; pinned dependencies/tasks; SBOM; signed/provenanced artifact where supported; controlled agents; workload-identity service connections authorized per pipeline; protected Azure DevOps Environments; digest promotion. | SCA/image scan, pipeline/environment audit, runtime anomaly; halt promotion and roll back digest. | Build-system compromise is a high-impact supply-chain risk; independent controls and recovery credentials are needed. |
| T16 Integrity | Partial pipeline run publishes incomplete Gold/projection data as current. | Quality gates, shadow build, and a governed status watermark written only after both data writes; explicit `freshness.as_of`/`is_stale` metadata. | Reconciliation and freshness alerts; withdraw projection and replay. | The current publisher writes are not one database transaction and do not propagate tombstones; partial rows can require rebuild even though the old watermark remains stale. Source omissions also need source-level control totals. |
| T17 Privacy | Production data copied to lower environment or broad support account. | Environment isolation, synthetic test data, export restrictions, just-in-time support access, masking/tagging. | Cross-environment access/export audit, periodic entitlement review. | Screenshots/manual exports require policy and user training beyond technical controls. |

## Priority abuse cases

### Cross-customer enumeration

An authenticated caller cycles through customer IDs. APIM rate limiting slows the attempt, but the decisive control is object-level authorization inside the API. Tests must assert `404` or policy-approved denial without revealing whether another customer exists. Alert on high denied-ID cardinality per caller.

### Plausible data poisoning

A compromised authorized producer sends schema-valid but false transactions. Schema validation will not catch this. Require per-source volume/amount controls, source-to-bronze reconciliation, distribution anomaly alerts, bounded blast radius through source-specific identities, and a documented source suspension/replay process.

### Privileged reclassification

A rule publisher changes a high-volume merchant category. Publish immutable versions only after conflict checks, sampled impact comparison, business approval, and signed release evidence. Never mutate historical classifications silently; perform a named replay with before/after reconciliation.

### Exfiltration through observability

Debug logging or audit exports can become a shadow copy of sensitive data. Use allowlisted fields, hash/pseudonymous identifiers where correlation is needed, restricted workspaces, short operational retention, and production tests that inspect logs after representative errors.

## Key management and secret response

Managed identities are preferred because they avoid application-held credentials. Where a secret is unavoidable, it has a named owner, use, rotation interval, expiry, and revocation test in Key Vault. On suspected exposure: revoke or disable first, capture evidence without echoing the value, rotate dependent configuration, restart/redeploy workloads to clear cached credentials, validate audit history, and document the exposure window.

Customer-managed encryption keys should be introduced only from a policy requirement and with tested key availability, backup, rotation, deletion protection, separation of duties, and disaster recovery. A key outage can become a data outage.

## Security verification checklist

- Threat model approved by platform, application, data, and security owners.
- Entra application roles/groups and customer-claim mapping tested positively and negatively.
- Managed identities have only required actions at the narrowest practical scope.
- Storage keys and runtime connection strings are absent from code, images, logs, ordinary pipeline variables, and Terraform outputs. Any unavoidable bootstrap secret in Terraform plan/state is documented, delivered through a Key Vault-backed variable group, tightly protected, rotated, and removed from the target design where service identity permits.
- Public reachability and private DNS tests match the intended production profile.
- Both ADLS `dfs` and `blob` paths work through private endpoints where required.
- API fuzz, authorization, injection, rate-limit, CORS, and security-header tests pass.
- Dependency, container, source, IaC, and secret scans meet the release policy.
- Unity Catalog grants, workspace bindings, external locations, row/column policies where used, and audit access are reviewed.
- Restore/replay and incident procedures preserve integrity and do not bypass approval.
- Break-glass identities are monitored, tested, time-bound, and stored outside normal dependency paths.

## Review triggers

Review this model at least quarterly for a production service and whenever the solution adds PII fields, a source or consumer, customer-managed keys, public connectivity, cross-region replication, machine-learning categorization, external sharing, a new cloud, or a material change to the Databricks compute/networking model.
