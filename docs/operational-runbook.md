# Operational runbook

## Scope and ownership

This runbook covers the transaction ingestion, Databricks transformation, Gold publication, optional PostgreSQL projection, and read API. Replace role placeholders with the organization's on-call schedules and escalation paths before production.

| Role | Accountable for |
|---|---|
| Service owner | Customer impact, SLO, incident command, stakeholder communication |
| Data platform on-call | Event Hubs, ADLS, Databricks jobs/pipelines, Delta/Unity Catalog |
| Application on-call | APIM, Container Apps API, PostgreSQL projection |
| Cloud platform on-call | Networking, DNS, Entra, Key Vault, policy, subscription limits |
| Data steward | Source reconciliation, quarantine decisions, category-rule approval |
| Security on-call | Identity compromise, exfiltration, malicious change, evidence handling |

## Severity guide

| Severity | Example | Initial response target |
|---|---|---|
| SEV-1 | Confirmed cross-customer disclosure, material data corruption, total production outage, unrecoverable ingestion | Page immediately; incident command and security engagement where relevant |
| SEV-2 | Freshness SLO breach, sustained API error rate, one critical source unavailable, projection significantly stale | Page service/data on-call |
| SEV-3 | Elevated rejects, intermittent degradation, failed non-critical job, cost anomaly | Working-hours or on-call ticket per policy |
| SEV-4 | Cosmetic dashboard/documentation issue, non-urgent optimization | Backlog |

Use the organization's formal severity and notification policy if it differs.

## Minimum dashboard

Display by environment and source:

- accepted events/files per minute and oldest unprocessed event age;
- Event Hubs incoming/outgoing rate, throttling, consumer lag proxy, and partition skew;
- last successful Lakeflow run, run duration, retries, checkpoint age, and failed task;
- bronze/silver/gold row deltas, duplicate ratio, rejection ratio, reconciliation variance, and API `freshness.as_of` age;
- projection last committed version, row delta, reconciliation, and lag;
- API request rate, p50/p95/p99 latency, 2xx/4xx/429/5xx, dependency time, replicas, CPU, memory, and restarts;
- Key Vault/identity/network authorization failures;
- daily Databricks, Event Hubs, storage, logs, database, API, and egress cost trend.

Never put raw payloads, account numbers, tokens, or unrestricted merchant descriptions on operational dashboards.

## First ten minutes of any incident

1. Confirm environment, alert timestamp, scope, and whether impact is ingestion, processing, projection, API, or security.
2. Check recent deployments, rule publications, infrastructure changes, secret/key rotation, source releases, and Azure service health.
3. Record a correlation ID, pipeline run ID, source, and affected time range. Do not paste sensitive payloads into the incident channel.
4. Establish whether data is lost, delayed, duplicated, incorrectly classified, or merely unavailable to serve.
5. Contain first: stop a bad deployment, suspend a compromised source/identity, or mark stale data unavailable. Avoid deleting checkpoints or tables.
6. Assign incident command, technical lead, communications owner, and scribe for SEV-1/2.
7. Preserve logs/audit references and note all manual changes. Use break-glass access only under policy.

## Alert playbooks

### Event backlog or freshness breach

**Confirm:** Compare incoming rate, outgoing rate, oldest-event age, throttling, partition distribution, adapter failures, Lakeflow status, and downstream storage errors. Determine whether the watermark is event-time lateness or processing delay.

**Mitigate:**

1. If a deployment caused the change, stop/cancel the failing run and roll back the artifact/configuration.
2. If compute is saturated and the downstream path is healthy, scale within the approved ceiling.
3. If one partition/key is hot, do not blindly add consumers beyond useful partition parallelism; reduce producer rate if possible and prepare a tested repartitioning change.
4. If downstream is unavailable, preserve input in Event Hubs/landing and extend retention only through an approved change before expiry risk.
5. If poison data blocks work, quarantine the bounded record set and continue only if policy permits.

**Recover:** Resume from the existing checkpoint, watch duplicate/reject/reconciliation metrics, and confirm Gold and projection watermarks catch up. Do not claim recovery until freshness remains within target for a stable observation window.

### Lakeflow job or pipeline failure

**Confirm:** Locate the first failed task and classify it as code/configuration, identity, network/DNS, source schema, capacity/quota, data quality, or platform incident. Check the last successful run and checkpoint without exposing secret values.

**Mitigate:** Roll back a recent code/config release; restore expired access through the normal identity path; quarantine an isolated incompatible record/file; or pause downstream publication when correctness is uncertain. Retry only known-transient failures with a bounded budget.

**Never:** Delete or edit a production streaming checkpoint as a first response, disable quality gates to make a run green, or mutate Gold data directly without a recorded correction plan.

### Rejection ratio spike

**Confirm:** Group by source, schema version, reason code, and first-seen time. Sample data only in an approved restricted environment. Compare source release/change notices and adapter version.

**Mitigate:** If the source violated contract, suspend or quarantine that source while other sources continue. If a backward-compatible field appeared, preserve it in bronze and release a tested adapter change. If the platform regression caused rejection, roll back.

**Recover:** Reprocess only the rejected source/time slice after the fix. Reconcile accepted + rejected + duplicates to ingress controls.

### Gold reconciliation failure or suspected corruption

**Confirm:** Freeze projection publication for affected partitions. Compare bronze, silver, and Gold counts/amounts by source, customer, currency, and date; identify the earliest bad processing version.

**Mitigate:** Keep serving the last known-good snapshot with an accurate `freshness.as_of` and `is_stale` marker, or return controlled unavailability. Revoke a malicious/incorrect rule set or artifact.

**Recover:** Build corrected partitions in shadow tables/checkpoints, run full reconciliation and authorization/privacy checks, then promote through a reviewed operation. Preserve old versions according to retention and incident policy.

### Projection stale or PostgreSQL unavailable

**Confirm:** Check Gold freshness first, then projection job status, last projected Delta version/watermark, database connections, locks, storage, CPU, replicas, and network/identity errors.

**Mitigate:** Keep stale status explicit. Route only pre-approved low-volume operations to the Databricks SQL adapter if its capacity and authorization behavior are tested; otherwise return `503` with retry guidance. Scale/fail over PostgreSQL according to its own approved plan.

**Recover:** Restart projection from the last committed version using idempotent upserts. For rebuild, use a new schema/table, validate counts and amounts, then switch the API atomically. Do not manually patch customer aggregates.

### API latency or error-rate breach

**Confirm:** Separate APIM, Container Apps, database, Databricks SQL, Entra, DNS, and network latency. Inspect request shape, caller, endpoint, replica saturation, database pool, slow queries, recent deployment, and 429s.

**Mitigate:** Rate-limit abusive/high-cost callers; roll back the API image or configuration; scale within budget; disable a non-critical expensive endpoint by feature flag; preserve health endpoints for platform use.

**Recover:** Run authenticated smoke and authorization-negative tests through APIM, verify dependency and end-to-end p95, then restore normal quotas deliberately.

### Identity, Key Vault, or private-network failure

**Confirm:** Check token audience/issuer/expiry, managed identity assignment, RBAC changes, Key Vault access policy/RBAC, private endpoint state, DNS resolution from the actual workload subnet, routing, firewall, and certificate/key lifecycle.

**Mitigate:** Revert the specific recent configuration. Use break-glass only if the incident impact and policy justify it. Do not enable broad public access as an undocumented workaround.

**Recover:** Test from the workload, not an operator laptop; verify public access remains at intended state; remove temporary grants; reconcile the fix to IaC and audit the access window.

### Suspected credential compromise or data exfiltration

Treat as a security incident. Preserve evidence; disable/revoke the identity or secret; block the path; engage security and legal/privacy functions; identify accessed resources and time window from Entra, Azure, Key Vault, storage, Databricks, APIM, and application audit sources; rotate dependent credentials; redeploy to clear caches; and validate the attacker cannot use a secondary path. Do not destroy resources or logs before evidence owners approve.

### Cost anomaly

**Confirm:** Attribute change to workspace/job/cluster or serverless usage, Event Hubs units, log ingestion, storage operations/capacity, database compute, Container Apps replicas, APIM tier, Private Link traffic, or egress. Compare workload volume and recent retention/debug changes.

**Mitigate:** Stop orphaned or runaway non-production compute, restore autoscaling ceilings, disable unintended verbose logging, and apply approved retention. Do not stop production pipelines solely to meet a budget alert without service-owner approval.

## Safe replay procedure

1. Open a change/incident record with source, UTC start/end, reason, expected records/amounts, processing version, rule-set version, owner, and approval.
2. Verify raw data coverage and integrity; confirm the replay will not exceed source/Event Hubs retention.
3. Choose a replay ID and **new checkpoint**. Write to shadow silver/Gold targets or a partition replacement workspace; do not mix replay and live checkpoint state.
4. Bound the read by source and event/file identity, not only ingestion time. Preserve original provenance and add replay metadata.
5. Run quality, duplicate, authorization classification, and aggregate reconciliation checks. Compare against source control totals where available.
6. Pause only the affected publication step, then promote via atomic view/table switch or controlled Delta partition merge with optimistic concurrency handling.
7. Let the projection consume the promoted Gold version idempotently; verify API `freshness.as_of`, counts, and amounts.
8. Retain evidence and shadow data for the approved validation period, then clean up under policy. Close only after freshness and error metrics stabilize.

## Rollback procedure

### API/configuration

Route traffic to the previous healthy Container Apps revision or redeploy the previously promoted image digest. Restore compatible configuration, run health plus authorization smoke tests, and keep the failed revision/evidence for analysis.

### Pipeline code

Stop new publication, redeploy the previous versioned job/pipeline artifact, and resume from the compatible checkpoint. If the code changed state/schema incompatibly, use a forward fix or isolated replay; never force an older binary against incompatible state without a tested migration.

### Schema

Prefer expand/migrate/contract. During rollback, keep additive columns and route readers to the previous compatible view. Destructive rollback requires restored/shadow data and approval.

### Categorization rules

Publish a new rule-set version that supersedes the bad version. Historical correction is a separate, named replay; do not overwrite the audit trail.

## Regional recovery exercise

The reference strategy is active region plus warm redeploy/replay. A production plan must name the secondary region and verify feature/SKU availability.

1. Incident command declares regional failover and freezes conflicting writes/deployments.
2. Establish the authoritative input boundary and last confirmed offsets/files/Gold version.
3. Deploy/activate pre-reviewed IaC in the recovery region using pinned artifacts and recovery-safe identity/key procedures.
4. Restore or fail over the serving database and storage/event components according to their selected redundancy features; do not assume every service shares one failover mechanism.
5. Attach/validate Databricks workspace, Unity Catalog/storage access, private DNS, and job configuration for the recovery region.
6. Replay from the agreed recovery point with deduplication, build Gold, reconcile, and rebuild the projection.
7. Run security, data-quality, API, and observability checks before DNS/gateway cutover.
8. Monitor duplicates, gaps, latency, and cost. Document measured RPO/RTO.
9. Plan failback as another controlled migration; do not reverse automatically while state authority is unclear.

## Routine operations

| Frequency | Activity |
|---|---|
| Daily | Review freshness, failures, rejects, reconciliation, security alerts, and cost anomalies. |
| Weekly | Review capacity/skew, failed retries, quarantine aging, expiring credentials/certificates, dependency alerts, and non-production waste. |
| Monthly | Patch dependencies/base images, review access and drift, test restore sample, inspect retention/lifecycle execution, and update capacity forecast. |
| Quarterly | Run replay and incident game day, review threat model/ADRs/SLOs, validate break-glass, and test regional recovery components. |

## Incident closure evidence

Capture customer impact and exact UTC window, detection source, root and contributing causes, affected data/source/version, containment and recovery actions, reconciliation proof, RPO/RTO/SLO outcome, security/privacy assessment, all manual changes, corrective owners/dates, and the test/alert/runbook change that prevents recurrence.
