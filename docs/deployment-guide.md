# Deployment and promotion guide

## Deployment contract

The repository is designed to prove the solution locally and provide an Azure foundation, not to impersonate an enterprise landing zone. Deployment has three layers:

1. **Local runtime:** build, test, and run the API/pipeline logic with Docker and synthetic data.
2. **Repository IaC foundation:** the Terraform root under `infrastructure/terraform/azure` creates application-owned Azure resources and a Unity Catalog namespace.
3. **Production landing-zone integration:** shared API ingress/WAF, private endpoints and DNS, egress controls, centralized identity/policy/SIEM, remote Terraform state, and recovery-region controls are integrated by the owning enterprise platform teams.

Do not mark layer 3 complete merely because a Terraform plan succeeds.

## Azure prerequisites

Before planning infrastructure, confirm:

- an Azure subscription and region approved for confidential financial data;
- sufficient quotas and regional availability for the selected Databricks, Event Hubs, Container Apps, PostgreSQL, APIM, and networking profiles;
- existing Entra groups for data engineers, API readers, operators, and deployment identities;
- an Azure Databricks account, Unity Catalog metastore in the target region, and permission to attach/create workspace objects;
- a private DNS/routing model and an approved path for CI agents and operators if public access will be disabled;
- an encrypted Azure Storage backend for Terraform state with versioning/retention, narrow RBAC, locking behavior validated for the chosen backend, and break-glass recovery;
- an Azure DevOps project with Azure Repos branch policies, multi-stage Azure Pipelines, protected `dev`, `test`, and `prod` Environments, and separated plan/apply permissions;
- Azure Resource Manager service connections using workload identity federation and authorized only for the pipelines that need them; avoid long-lived client secrets and do not grant access to all pipelines;
- non-secret configuration in environment-scoped variable groups and residual secrets in Key Vault-backed variable groups with approvals/checks on sensitive resources;
- an approved container registry, base-image policy, log destination, budgets, resource tags, and incident ownership;
- a named data owner who approves classification, retention, residency, source contracts, and customer authorization claims.

Use the provider/tool constraints in `infrastructure/terraform/azure/versions.tf`; do not copy version numbers from this guide. Pin CI actions and container bases to reviewed versions or digests.

## Environment model

Use independent state and resource boundaries for `dev`, `test`, and `prod`. At minimum, separate resource groups, Databricks workspaces/catalogs, storage, Event Hubs consumer groups, identities, Key Vaults, database, monitoring, and deployment approvals. A production catalog or storage credential must not be usable from a lower-environment workspace.

Keep configuration non-secret and environment-specific. Secrets enter only through a secret store or ephemeral pipeline channel and must not be committed in `.tfvars`, `backend.hcl`, source control, or shell history. Terraform plans and state can still contain sensitive provider values even when the CLI redacts them. The sample Terraform currently requires a bootstrap PostgreSQL administrator password; it therefore makes its plan/state sensitive. Protect both artifacts, rotate the bootstrap credential after configuration, and move application access to Entra authentication when the selected PostgreSQL design supports it.

## Phase 1 — Verify the local artifact

Follow the repository root README for the exact Docker commands. A release candidate must, on a clean machine:

1. build images without secrets or developer-only files in the build context;
2. start its local database and API;
3. apply PostgreSQL schema changes explicitly with Alembic and seed only synthetic local data;
4. process both mock source formats;
5. return deterministic summary/category results and freshness metadata;
6. pass health, duplicate/replay, invalid-record, pagination, and cross-customer authorization tests;
7. stop and restart without data corruption.

The local SQLite option described by the API module is a convenience smoke path; Docker/PostgreSQL is the production-like local integration path.

## Phase 2 — Bootstrap Terraform state and identity

Create the state backend through a separately owned bootstrap process. Grant the CI plan identity read plus narrowly scoped planning permissions; grant the apply identity only the permissions required to create the application resources and role assignments. Protect production apply with environment approval.

Authenticate locally with Azure CLI only for development diagnostics. In Azure Pipelines, use workload-identity Azure service connections to obtain short-lived credentials. Prefer the current Microsoft Entra issuer pattern supported by Azure DevOps, and authorize each pipeline individually. Confirm the executing principal, subscription, tenant, and state key before every plan/apply.

Define production approvals and checks on the Azure DevOps Environment and, where appropriate, the service connection, variable group, agent pool, and repository. Checks are administered outside pipeline YAML so a YAML-only change cannot remove its own production approval. Separate the identities used for Terraform plan/read from production apply/write when the landing zone supports that model.

Link sensitive deployment values from Azure Key Vault into a variable group; never echo them. A Key Vault-linked variable group maps selected secret names, so additions or renames must be deliberately updated and tested. Prefer secretless deployment even when a variable group is available.

Never pass a saved plan between environments. A saved plan is environment- and state-specific.

## Phase 3 — Plan and create the Azure foundation

From `infrastructure/terraform/azure`, the intended flow is:

```bash
terraform fmt -check -recursive
terraform init -backend-config=<approved-backend-config>
terraform validate
terraform plan -var-file=environments/<environment>.tfvars -out=tfplan
terraform show tfplan
terraform apply tfplan
```

In the Azure Pipeline **Plan** stage, supply sensitive variables through a Key Vault-backed variable group or a secretless alternative; do not type them into transcripts. Publish the binary `tfplan`, a human-readable redacted summary, lock/provider metadata, and a checksum as a restricted, short-retention Azure Pipeline artifact. Treat the binary plan as sensitive because provider data can be embedded. Review the plan for the correct subscription/region, public-network flags, role-assignment scope, resource deletions/replacements, diagnostic coverage, redundancy, retention, tags, and SKU/cost changes.

The **Apply** stage targets the protected Azure DevOps Environment, waits for approvals/checks, downloads the exact plan artifact from the same pipeline run, verifies its checksum and source commit, reinitializes the same Terraform/provider configuration, and runs `terraform apply tfplan`. It must not create a second unreviewed plan. If state, configuration, provider lock, approval scope, or artifact integrity changed, fail and run Plan again.

The first foundation apply should leave `api_image` empty. It provisions the application foundation before the image exists. Current IaC includes a resource group; monitoring workspace; non-overlapping environment VNets/subnets; VNet-injected Premium Databricks workspace with no public cluster IPs; ADLS Gen2 containers; Databricks access connector; Event Hubs; Key Vault; private PostgreSQL; ACR; a private-load-balancer Container Apps environment/private DNS; and Unity Catalog storage credential, external location, catalog, schemas, managed Volumes, and deploy/runtime grants.

That list is a code inventory, not a production-hardening claim. In particular, the current foundation keeps ADLS, Event Hubs, Key Vault, and ACR public endpoints enabled and does not create APIM, WAF, shared private endpoints/DNS for those services, central egress, or a recovery-region stack.

## Phase 4 — Build and promote the API image

1. Run lint, unit, integration, contract, security, and image tests.
2. Generate an SBOM and scan dependencies/base layers under the organization's severity policy.
3. Build once in CI; tag with commit and release identifiers, then record the immutable registry digest.
4. Sign/attest the artifact when the enterprise supply-chain platform supports it.
5. Publish the image digest, SBOM, source-commit/checksum traceability metadata, and any
   enterprise-generated signed provenance as Azure Pipeline artifacts. Promote the same digest
   through Azure DevOps Environments; do not rebuild source separately for production.
6. Apply Terraform again with `api_image` set to the immutable digest, not a mutable tag.
7. Run `alembic upgrade head` as a controlled migration task before shifting traffic; use expand/migrate/contract so the previous and new API revisions can overlap safely.
8. Apply the reviewed `databricks/sql/postgres_serving_schema.sql` with the migration identity after Alembic; it validates the base/status tables and creates only the serving projection's detail, aggregate, and status ingest views/triggers. The idempotent helper provisions separate `txhub_api` and `txhub_publisher` logins from generated Key Vault passwords and grants only read-table/status and ingest-view rights, respectively.
9. Run readiness and authenticated API smoke tests through the intended gateway path.

The API managed identity receives ACR pull/Key Vault secret rights in the foundation, and the container receives only the `txhub_api` read URL. The privileged migration URL is used ephemerally by the protected release job. Continue toward secretless database authentication where supported; do not grant the container a broad Contributor or PostgreSQL administrator role.

## Phase 5 — Deploy Databricks assets

After the workspace, external location, catalog, and schemas exist:

1. package the Python transformations and pipeline/job definitions from Azure Repos;
2. validate code and configuration in `dev` using synthetic data;
3. validate and deploy a Databricks Declarative Automation Bundle (formerly Asset Bundle) with pinned Databricks CLI tooling: `databricks bundle validate -t <environment>` followed by `databricks bundle deploy -t <environment>`;
4. bind each target to its environment catalog, file landing Volumes, environment-isolated JDBC connection, and dedicated service-principal `run_as` identity;
5. run a bounded canary input and verify bronze provenance, silver normalization/deduplication, quarantine reasons, Gold reconciliation, lineage, and audit events;
6. publish the optional PostgreSQL projection only after Gold quality gates pass;
7. record the Azure Repos commit, Azure Pipeline run, bundle target, job/pipeline IDs, configuration hash, processing version, and rule-set version.

The checked-in bundle has separate `dev` and `prod` targets; add a reviewed `test` target before introducing that environment. Keep workspace URL, catalog/schema, runtime service identity, landing paths, JDBC connection, and compute policy in target configuration or secure pipeline variables. Production bundle deployment runs from its protected Azure DevOps Environment using federated deployment identity and configures the separate runtime identity. `bundle run` is a deliberate smoke/canary step, not an implicit permission to execute every production job.

Do not paste Event Hubs connection strings into notebooks. Prefer Entra-based authentication and a supported secretless path; if a residual secret is required, reference Key Vault through an approved integration and rotate it.

## Phase 6 — Integrate production landing-zone controls

The following are production-profile gates and are intentionally account/topology dependent:

### Ingress and API

- Place the API behind API Management; validate Entra tokens, audience, issuer, expiry, and required claims.
- Apply quotas, bounded request/body sizes, correlation headers, API version policy, and redacted errors.
- Keep customer/object authorization in the API.
- If the API is internet-facing, add the enterprise-standard DDoS/WAF edge such as Azure Front Door Premium or Application Gateway WAF. API Management is an API gateway and is not itself a general-purpose WAF.
- Restrict Container Apps ingress to the intended gateway/private path and validate platform health-probe reachability.

### Private networking

- Create the service-specific private endpoints and private DNS zones required by the selected topology for ADLS, Event Hubs, Key Vault, ACR, Databricks front/back/serverless paths, Container Apps, APIM, and any shared services.
- For ADLS Gen2, configure and test both `dfs` and `blob` endpoints.
- Verify name resolution from CI, operator, Container Apps, and Databricks compute paths; a laptop DNS test is insufficient.
- Validate egress allowlists for Entra, Azure/Databricks control-plane dependencies, package repositories or internal mirrors, and monitoring.
- Only then disable public network access and repeat deployment, runtime, restore, and break-glass tests.

Azure Databricks has different inbound, classic-compute back-end, and serverless outbound Private Link patterns. Select and test the pattern that matches the compute mode; do not assume one private endpoint covers all traffic.

### Governance and observability

- Bind production catalogs/storage credentials to production workspaces and grant groups least privilege.
- Configure diagnostic settings and native Databricks audit/system-table access. Do not assume Azure diagnostic export contains every Databricks audit event.
- Route only approved telemetry to central SIEM/Log Analytics and protect it as sensitive.
- Apply budgets, Defender/Azure Policy controls, resource locks where appropriate, backup policies, retention/lifecycle, and ownership tags through the landing zone.

## Release pipeline and gates

```mermaid
flowchart LR
    PR["Azure Repos PR\nbranch policies"] --> STATIC["Azure Pipeline: validate\nlint, tests, IaC and security scans"]
    STATIC --> BUILD["Build once\nTrivy + SBOM + release artifact"]
    BUILD --> PLANF["Plan foundation\nchecksum-bound artifact"]
    PLANF --> APPLYF["Foundation Environment\napply exact plan"]
    APPLYF --> BUNDLE["Live bundle validation"]
    BUNDLE --> IMAGE["Release Environment\npush immutable image"]
    IMAGE --> PLANR["Plan release\ndigest-bound artifact"]
    PLANR --> DEPLOY["Release Environment\napply + migrate + bundle deploy"]
    DEPLOY --> VERIFY["Private readiness/digest check"]
    VERIFY --> GATE["Canary + reconciliation + alerts\nmanual pre-unpause/promotion evidence"]
```

Implemented multi-stage Azure Pipeline:

| Stage | Identity and artifact behavior |
|---|---|
| `Validate` | No environment credentials; tests API/pipeline logic, validates/scans Terraform, builds and Compose-smoke-tests one commit-tagged image from a digest-pinned base, blocks unapproved HIGH/CRITICAL image/source dependency findings plus secret/misconfiguration findings, and publishes a checksum-bound release candidate plus SBOM/report. |
| `PlanFoundation_<env>` | Uses the environment plan connection and state; publishes a sensitive binary plan, source commit, and checksum. |
| `ApplyFoundation_<env>` | Protected `-foundation` Environment; applies the exact reviewed plan with the write connection. |
| `ValidateBundle_<env>` | Uses the plan connection to validate the bundle live against the provisioned workspace before image/release mutation. |
| `PublishImage_<env>` | Protected `-release` Environment; pushes the build-once image to the environment ACR and records its immutable digest. |
| `PlanRelease_<env>` | Plans the API digest against the same environment state and publishes another checksum/source-bound plan. |
| `DeployRelease_<env>` | Protected `-release` Environment on the environment-specific private pool; applies the plan, runs Alembic/least-privilege role setup, and deploys the bundle with a separate `run_as` identity. |
| `Verify_<env>` | Private readiness, live ARM-to-Terraform digest equality, and unauthenticated-access denial checks. Bounded data canary, reconciliation, alert, authorized/customer-scope, capacity, and resilience evidence remain explicit pre-unpause/production approval gates. |

Azure Repos branch policies require reviewed PRs, successful build validation, no direct production-branch pushes, and resolved comments. A sanitized public GitHub mirror can be updated after release for the assessment submission; GitHub credentials or workflows are not required for production delivery.

Production promotion is blocked by unexplained IaC drift, destructive plan changes without an approved migration, unresolved critical/high security findings under policy, failed data reconciliation, incompatible API/event schema, missing rollback/replay evidence, or missing monitoring/runbook ownership.

## Post-deployment verification

- Confirm expected private/public reachability from inside and outside approved networks.
- Resolve all private names from each runtime and administration path.
- Verify managed identities and group grants by attempting one allowed and one denied operation.
- Publish one unique canary and one duplicate; confirm one canonical transaction and one aggregate contribution.
- Publish one invalid event/file; confirm quarantine and alert without pipeline blockage.
- Trace the canary through landing/Event Hubs, bronze, silver, Gold, projection, and API.
- Verify `freshness.as_of`, `data_from`, `data_to`, `is_stale`, and `threshold_seconds`; pagination; rate limits; `401`; `403`/non-enumerating `404` object denial; and sanitized `5xx` behavior.
- Trigger a synthetic warning alert and confirm routing and runbook link.
- Confirm backups/retention are configured and execute a sample restore; configuration screenshots are not restore evidence.
- Compare deployed resources and catalog grants with Terraform and capture the release evidence bundle.

## Rollback and failed deployment

For an API-only failure, route to the previous healthy Container Apps revision or redeploy the previous digest, then run authenticated and authorization-negative smoke tests. For a pipeline failure, stop publication and redeploy the previous compatible code/configuration; preserve checkpoints. For a breaking state/schema change, use expand/migrate/contract or a forward fix—do not force a binary rollback over incompatible state. For a bad rule release, publish a superseding version and perform historical replay separately.

Terraform rollback is a new reviewed plan from version control, not `terraform destroy`. Never destroy production storage, state, catalog objects, checkpoints, Key Vault, or database to reverse an application release.

## Decommissioning

Decommission through a separately approved plan: stop producers, capture final offsets/watermarks, satisfy retention/legal hold, export required audit evidence, revoke consumers and identities, verify dependent consumers, back up recoverable data, remove API routing, and only then remove resources in dependency order. Protect state and recovery evidence for the required period. Report what was deleted and how/for how long it remains recoverable.
