# Test strategy

## Goals

Testing must show that the system is correct under retries and bad data, secure across customer boundaries, operable during failure, and deployable from a clean environment. A green unit suite alone is insufficient evidence for an integration platform.

## Test layers

| Layer | Scope | Typical runtime | Required evidence |
|---|---|---|---|
| Static | Lint, secret scanning, dependency/container/IaC policy; enterprise SAST and license policy before production | Every commit/PR for repository gates; pre-production for enterprise additions | Machine-readable reports and zero policy-blocking findings |
| Unit | Normalization, decimal/currency handling, fingerprinting, dedup precedence, rule matching, aggregate math, API validation | Every commit/PR | Deterministic tests and branch coverage report |
| Contract | Source adapters, canonical event versions, API response behavior, projection schema; formal OpenAPI compatibility before a breaking API promotion | Every PR for implemented fixtures; before API promotion for formal compatibility | Producer/consumer fixtures and response-contract results; add the approved OpenAPI compatibility report before production |
| Component | API with isolated database; transformation functions with local Spark/Delta-compatible fixtures where supported | Every PR | Query, migration, pagination, authorization, and quality results |
| Integration | PostgreSQL container, mock source, event/file adapter, pipeline boundaries, checkpoint/restart | PR/nightly | Disposable-environment logs and reconciliation report |
| Cloud integration | Entra, Event Hubs, ADLS, Databricks, Unity Catalog, Key Vault, private DNS, Container Apps/APIM | Pre-production | Named canary trace and allowed/denied access evidence |
| End to end | Source-to-bronze-to-silver-to-Gold-to-projection-to-API | Pre-production and release | Counts, amounts, lineage, freshness, and response assertions |
| Non-functional | Load, soak, resilience, restore/replay, security, cost guardrail | Scheduled/release | SLO percentiles, recovery timings, scan/pentest output, cost observation |

## High-value deterministic cases

### Normalization

- Source A and B represent the same business values with different names/formats and produce the same canonical shape.
- Decimal scale and negative/positive conventions are normalized without binary floating-point error.
- UTC conversion handles source offsets and daylight-saving boundaries; original values remain in bronze.
- Unsupported currency, malformed amount, missing ID, invalid direction, impossible date, and oversized payload receive stable rejection codes.
- Unknown additive fields survive raw ingestion and do not break compatible consumers.

### Identity, duplicates, and late data

- Identical source IDs retry across the same and different batches without increasing canonical or aggregate totals.
- Conflicting payloads with the same source ID follow a declared policy and raise an integrity signal.
- Out-of-order and late records update the correct event-time period.
- Checkpoint restart processes only uncommitted input.
- Fingerprint fallback is stable across runs; collision/ambiguity fixtures are rejected or surfaced.

### Categorization

- Exact, normalized, regex/pattern, and default matching behave deterministically.
- Priority, specificity, stable tie-break, effective start/end, and timezone boundaries are covered.
- Conflicting rules are rejected before publication.
- A rule-set version can reproduce historical results.
- Reclassification changes only the intended slice and produces a before/after impact report.

### Aggregation and reconciliation

- Counts and sums reconcile by source, customer, currency, direction, category, and day.
- Rejected and duplicate records are excluded once and visible in controls.
- Currency totals are never added across currencies unless a versioned FX policy explicitly converts them.
- Empty ranges, boundary timestamps, refunds/reversals, and high precision are covered.
- Gold and PostgreSQL projection agree at a named Delta/projection version.

### API

- Filters are bounded and validated; page/page-size pagination, total counts, stable sorting, and boundary pages are correct under a stable snapshot.
- Alembic upgrades an empty PostgreSQL database to `head`; upgrade from the previous supported release preserves data and remains compatible with overlapping API revisions.
- `freshness.as_of`, `data_from`, `data_to`, `is_stale`, `threshold_seconds`, and the correlation ID are returned consistently; the governed status watermark advances only after both projection writes. Projected-empty and local/unpublished-empty behavior are tested separately.
- A customer cannot access another customer's detail or infer existence through status/body/timing differences beyond the accepted policy.
- Missing/expired/wrong-audience/wrong-issuer tokens fail; roles/scopes are enforced in the application as well as APIM.
- SQL injection, oversized input, unbounded date range, invalid sort/filter, rate limits, and dependency timeout paths are tested.
- Live health does not depend on every downstream service; ready health reflects ability to serve and reveals no sensitive detail publicly.

## Test data

Use only synthetic data in CI and lower environments. Maintain small, reviewed golden fixtures for both sources plus generated datasets for volume and property testing. Include:

- duplicate and conflicting identifiers;
- late/out-of-order records and timezone edges;
- very large/small decimal amounts and multiple currencies;
- merchant text with Unicode, punctuation, markup-like strings, and PII-like content to test redaction;
- invalid schemas, truncated files, poison records, empty files, and file re-delivery;
- skewed customer distribution and a dominant hot key;
- rule precedence/conflict/effective-date boundaries.

Golden expected totals should be calculated independently of production aggregation code. Seed/random generation uses a fixed seed recorded in test output.

## Data pipeline verification

For each canary/release dataset, record this control equation by source and time slice:

```text
ingress records = accepted canonical identities + rejected identities + declared duplicates
```

Then verify Gold totals against eligible silver detail and the projection against a named Gold version. A mismatch blocks publication; it is not converted to a warning to keep a pipeline green.

Lakeflow expectations should be classified:

- **drop/quarantine:** record-specific, understood bad data that must not block unrelated records;
- **fail update:** an invariant whose violation makes the published dataset unreliable;
- **observe:** early-warning distribution or completeness signal that has a separate alert threshold.

## Resilience tests

Run in a disposable or approved test environment:

1. kill/restart an adapter during publish and prove safe retry;
2. restart the pipeline from its checkpoint and prove no double counting;
3. introduce a poison record/file and prove bounded quarantine;
4. throttle or temporarily deny Event Hubs, ADLS, Key Vault, database, and DNS separately;
5. create partition skew and a 3× burst for the proposed duration;
6. make the projection fail after Gold commits, then resume idempotently;
7. deploy a bad API revision and time rollback to the prior digest;
8. replay a bounded historical slice through shadow tables and reconcile promotion;
9. restore the database/configuration from backup to an isolated target;
10. exercise the regional recovery runbook and record achieved RPO/RTO.

Do not run destructive fault injection against production without an approved game-day scope and abort criteria.

## Performance approach

Define a traffic model before quoting capacity: average and peak events/sec, event size, source/file cadence, key cardinality/skew, API endpoint mix, concurrency, response sizes, retained history, and expected category-rule complexity.

- Run API load through APIM to the actual projection dependency; report p50/p95/p99, errors, 429s, pool/CPU, and cost-relevant scale.
- Measure stream freshness and oldest-event age while applying steady load, 3× burst, late data, and hot-key skew.
- Soak long enough to expose connection leaks, checkpoint growth, small-file accumulation, autoscale oscillation, and logging cost.
- State the environment/SKU/configuration with every result. Never generalize laptop or development-SKU numbers to production.

## Security tests

- Secret scan Git history/current tree, image layers, generated plans, logs, and configuration artifacts.
- Run the repository's dependency, container, secret, configuration, and SBOM gates. Add the
  organization's approved SAST and license-policy tools before production promotion.
- Scan Terraform and validate policy for encryption, public exposure, identity, retention, diagnostics, and destructive changes.
- Test APIM/Entra token validation and application authorization separately.
- Test direct Container Apps, storage, database, Key Vault, Event Hubs, and Databricks reachability from allowed and denied networks/identities.
- Verify Unity Catalog grants, workspace bindings, storage credential scope, and denial of path-based access.
- Fuzz API/event/file inputs and test SSRF-relevant URLs if any source configuration is user-controlled.
- Perform independent penetration testing before handling real financial data, scoped to both API and cloud/data-plane configuration.

## Release quality gates

Block promotion when:

- lint/unit/component/contract tests fail or branch coverage falls below the repository threshold;
- canonical or OpenAPI compatibility breaks without an approved version/migration;
- reconciliation differs unexpectedly or duplicate replay changes totals;
- cross-customer or privilege-negative tests fail;
- a policy-blocking vulnerability, secret, IaC exposure, or unsigned/untraceable artifact is present;
- Terraform shows an unapproved destructive replacement or unexplained drift;
- load/freshness targets fail under the agreed model;
- rollback, restore, replay, dashboards, alerts, or runbook ownership are missing.

A temporary exception requires risk owner, scope, compensating control, expiry, and tracked remediation; it is not a silent pipeline override.

## CI/CD test placement

| Stage | Tests |
|---|---|
| Azure Repos PR validation | Branch policy requires formatting/lint, unit, API/component, transformation and asset-contract tests, Terraform validation plus an advisory full Checkov report, enforced source dependency/secret/misconfiguration scanning, an image scan, and a PostgreSQL/API Compose smoke test. Live bundle validation begins only after the workspace exists. |
| Azure Pipeline build | Repeat the deterministic suite, build and smoke-test the image once, block unapproved HIGH/CRITICAL findings, generate an SPDX SBOM/report, and publish checksum-bound release artifacts. |
| Development Environment | Reviewed Terraform plan artifact/apply, Declarative Automation Bundle deploy, migrations, integration, source canary, data quality/reconciliation, API smoke |
| Test Environment | Promote same artifacts; end to end, Entra/private path, load/soak, failure injection, restore/replay, DAST |
| Production Environment | Approvals/checks, exact plan artifact apply, same digest/bundle promotion, canary, allowed/denied smoke, reconciliation, alert check, bounded SLO observation |
| Scheduled | Dependency refresh, drift, backup restore, cost/capacity, access review, game day |

## Release evidence bundle

Retain the Azure Repos commit and PR policy result, Azure Pipeline run/stage outcomes, service-connection and Environment approval identities, Terraform plan checksum/redacted summary, container/package digest, Declarative Automation Bundle target/deployment IDs, dependency lock/SBOM/scan results, test and coverage reports, canonical/OpenAPI compatibility result, canary lineage, reconciliation totals, performance percentiles with configuration, security negative tests, restore/replay/rollback timing, alert verification, approvals, and known exceptions. Keep the evidence bundle free of secrets and raw customer data.
