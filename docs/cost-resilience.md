# Cost and resilience considerations

## Decision posture

Cost and resilience are workload decisions, not properties obtained by listing cloud services. Establish the event/API traffic model, retention, data volume, freshness, RPO/RTO, compliance controls, and selected regions first; then measure and size with the current Azure/Databricks pricing tools and service quotas.

The reference profile favors a single active region with zone-aware components and a tested warm regional recovery path. It avoids active-active write complexity until the business funds and requires it.

## Primary cost drivers and levers

| Area | Cost drivers | Safe levers | Risk to watch |
|---|---|---|---|
| Event Hubs | Tier/capacity, throughput units or processing units, partitions, retention, Capture, ingress | Right-size from measured peak; auto-inflate ceiling; compact payloads; separate consumer groups only when independently needed | Throttling and insufficient replay window if optimized too aggressively |
| ADLS/Delta | Bytes, redundancy, transactions, retained versions, landing/checkpoints, cross-region transfer | Lifecycle by data class; compact small files; partition sensibly; delete only under retention policy | Excess partitioning, small-file operations, premature deletion, geo-copy cost |
| Databricks | DBUs/VMs or serverless usage, runtime, concurrency, Photon/warehouse choices, idle time, retries | Job compute, autoscaling bounds, policies, auto-termination, incremental processing, schedule non-urgent work, optimize high-value tables | Scale oscillation, runaway retries, overfrequent micro-batches, idle all-purpose compute |
| Databricks SQL | Warehouse size, uptime, concurrency, scans | Auto-stop, result/cache-aware design, Gold aggregates, query limits, separate interactive and service workloads | Using analytical SQL for high-QPS point reads without measurement |
| PostgreSQL projection | Compute/HA, storage, IOPS, backups, replicas | Omit when latency does not justify it; API-shaped tables/indexes; retention; right-size after load test | Paying for a second serving system and operating projection consistency |
| Container Apps | vCPU/memory seconds, minimum replicas, requests, log volume | Right-size resources; bounded autoscale; dev scale-to-zero where acceptable; efficient health probes | Production cold start, downstream connection storm, uncontrolled max replicas |
| APIM/edge | Tier/units, gateways, networking, requests; WAF/Front Door if used | Select tier from network/SLA/scale need, cache only safe data, consolidate policies | Choosing tier by feature list without regional/network validation |
| Monitoring | Log ingestion, retention, queries, exported audit volume, alerts | Metrics first for high-cardinality rates, field allowlists, sampling, workspace/table plans, tiered retention | Losing forensic evidence or ingesting sensitive/raw payloads |
| Private networking | Endpoints, processing/data transfer, NAT/firewall, cross-zone/region traffic, DNS | Reuse approved shared topology, co-locate dependent services, remove orphan endpoints | Treating security paths as free or creating unnecessary cross-region flow |
| CI/CD and registry | Build minutes, storage, image transfer/scans | Build once, cache safely, retain supported releases/SBOMs, lifecycle unneeded layers | Mutable tags, deleting rollback artifacts, cross-region pulls |

## FinOps controls

- Tag every resource and Databricks workload with application, environment, owner, cost center, data class, and workload/job where supported.
- Create subscription/resource-group budgets and anomaly alerts; add Databricks usage dashboards/policies rather than relying only on the Azure invoice.
- Set maximum autoscale/capacity values and quotas deliberately. Autoscaling without a ceiling transfers a capacity incident into a cost incident.
- Separate unit economics: cost per million accepted events, per GiB processed/retained, per successful API request, and per active customer/period.
- Review rejection, duplicate, replay, and retry cost: bad data consumes the same infrastructure even when it produces no product value.
- Turn off non-production schedules outside agreed hours, but preserve testing windows and do not apply production RPO/RTO to disposable environments by habit.
- Use current Azure/Databricks pricing calculators with negotiated discounts and the actual region. This document intentionally contains no price figures that will become stale.

## Resilience by component

| Component | Expected failures | Design response | Recovery evidence |
|---|---|---|---|
| Source adapter | Timeout, rate limit, partial page, bad checkpoint, credential expiry | Bounded exponential retry with jitter; circuit breaker; durable checkpoint; idempotent publish; source-specific isolation | Restart at page/checkpoint, reconcile source control totals |
| Event Hubs | Throttling, hot partition, consumer outage, regional outage | Measured partition key/count, retention sized to longest recoverable outage, independent consumer group, optional Capture/producer archive, capacity ceiling | Backlog catch-up and retained-range replay test |
| ADLS Gen2 | Accidental change/delete, identity/DNS failure, regional outage | Restricted RBAC/ACL, soft-delete/backup/immutability where required and compatible, ZRS/geo strategy selected from RPO, lifecycle, both `dfs`/`blob` endpoints | Isolated restore and secondary-region procedure |
| Databricks pipeline | Code/schema error, compute shortage, checkpoint damage, platform outage | Versioned code/contracts, quality gates, checkpoints, job retry budget, shadow replay, workspace/IaC recovery | Resume and shadow replay with reconciliation |
| Delta/Unity Catalog | Bad merge/rule, permission change, accidental deletion | Delta history/retention sized for correction, immutable rule releases, Unity Catalog least privilege/audit, controlled promotion | Restore/rebuild named partitions and validate grants |
| Databricks SQL | Warehouse unavailable/saturated | Separate workload, autoscaling/auto-stop policy, API projection where justified, controlled stale behavior | Query canary and capacity/fallback decision test |
| PostgreSQL | Node/zone failure, corruption, full storage, connection exhaustion | Production HA, backups/PITR, connection limits/pool, optional geo backup/replica design, rebuildable projection | Timed restore/failover and full projection rebuild |
| Container Apps/API | Bad revision, replica/zone failure, dependency timeout | Multiple minimum replicas, zone-redundant environment where required/supported, readiness, revision rollback, bounded timeouts/retries | Synthetic checks during restart and revision rollback |
| APIM/edge | Policy error, unit/region failure, certificate/DNS issue | Policy as code/test, adequate tier/capacity, certificate monitoring, regional design driven by SLO | Authenticated canary and gateway rollback/failover test |
| Entra/Key Vault | Token/key/secret/certificate issue | Managed identity, cached-token behavior only as safe, expiry alerts, soft delete/purge protection, break-glass policy | Rotation/revocation and recovery drill |
| Azure Monitor | Alert/query failure, ingestion delay, excessive cost | Platform health checks, independent synthetic monitoring, metrics + logs + native audit, alert-as-code tests | Synthetic alert and incident evidence retrieval |
| Terraform/CI | State lock/loss, compromised runner, bad plan, artifact loss | Protected remote state, versioning, federation, protected environments, immutable digests, plan review | State recovery and known-good redeploy exercise |

## RPO/RTO decomposition

The provisional service targets are regional-disaster RPO ≤ 15 minutes and RTO ≤ 4 hours. These targets are feasible only if every critical dependency has a compatible design and the end-to-end exercise proves it.

```text
Service RPO = worst accepted-input/data/config recovery point across the path
Service RTO = detect + decide + provision/fail over + restore/replay + reconcile + cut over
```

Do not use an ADLS or PostgreSQL replication setting as the service RPO. Inputs still in a producer, Event Hubs, in-flight pipeline, checkpoint, catalog/control plane, rule/configuration, DNS, and deployment artifact all affect recovery.

### Inputs and analytical data

- Size Event Hubs retention to exceed the maximum expected outage plus detection and catch-up margin. Verify the selected tier and retention limits at deployment time.
- Preserve source replay capability or land accepted events/files independently when the RPO cannot tolerate Event Hubs loss/window expiry.
- Choose ADLS LRS/ZRS/GRS-family redundancy based on zone/region failure requirements, read/write behavior during failover, consistency, residency, and cost. The current sample uses ZRS for production; that alone is not cross-region recovery.
- Keep Delta history/raw retention long enough for the correction window and protect catalog/configuration definitions in version control/IaC.

### API serving

- The PostgreSQL projection is derivable, but a full rebuild can exceed RTO. Back up/replicate it when rebuild time is too long, while preserving the ability to rebuild for integrity incidents.
- Keep a last-known-good projection only when the API clearly exposes freshness and the business accepts stale reads. Otherwise fail closed with controlled unavailability.
- Databricks SQL fallback is permitted only for endpoints, concurrency, latency, and authorization paths proven in advance; an incident is not the time to invent a fallback.

## Current IaC profile versus production target

| Concern | Current repository foundation | Production decision still required |
|---|---|---|
| Storage | ADLS Gen2; production ZRS | Cross-region copy/backup, soft delete/immutability, lifecycle, exact RPO |
| Event Hubs | Standard; production starts at two throughput units, auto-inflate ceiling four, eight partitions, seven-day retention | Validate measured capacity, key skew, private endpoint, disaster-recovery/replay strategy |
| Databricks | Premium, VNet injection, no public cluster IPs, Unity Catalog | Front-end/back-end/serverless private connectivity, compute policies, recovery workspace |
| PostgreSQL | Private network; production zone-redundant HA, 35-day backup and geo-redundant backup setting | PITR/restore drill, Entra application auth, recovery-region behavior, RPO/RTO proof |
| Container Apps | VNet-integrated environment; production two-to-ten API replicas | Zone redundancy, ingress restriction, dependency scaling, revision strategy |
| Public endpoints | Event Hubs, Key Vault, and ACR remain public in sample | Private endpoints/DNS and disable-public sequence |
| API gateway | Not created | APIM tier/topology, WAF edge where internet-facing, certificates/DNS |
| Monitoring | Log Analytics and Application Insights foundation | Diagnostics/alerts/dashboards/SIEM routing, audit coverage, retention/cost |

## Capacity and partitioning

Derive capacity from a workload model. For event ingestion, measure payload bytes and events/sec, producer bursts, consumer processing, retention, and partition-key distribution. `customer_id` favors per-customer order but can create hot partitions; monitor the maximum-to-average partition rate. Changing partitioning semantics affects ordering and replay and should be an ADR/migration, not an emergency tweak.

For Delta, choose partitions from query/update patterns and data size, not source folder habits. Avoid very high-cardinality partition columns. Measure file sizes and compaction benefit. For the API, enforce date and page-size bounds, tune projection indexes from observed queries, and protect the database with timeouts and connection-pool limits. If deep offset/page scans become material, introduce a versioned seek-pagination contract based on measured need.

## Resilience validation cadence

- Monthly: restore a sample object/database backup and verify artifact/state availability.
- Quarterly: replay a source/time slice; roll back an API and pipeline release; validate break-glass and alert routing.
- At least annually or after major topology change: run a recovery-region exercise and record achieved RPO/RTO.
- After any material incident: add a regression/fault test and revisit capacity, runbook, and threat assumptions.

Resilience exists only where recovery has been timed and reconciled.
