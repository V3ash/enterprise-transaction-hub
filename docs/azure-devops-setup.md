# Azure DevOps setup

This guide is the exact operator setup for the checked-in `azure-pipelines.yml`. The YAML
implements `dev` and `prod`; it does not currently define a separate `test` deployment target.
All setup below is performed in the Azure DevOps project UI or its administrative API before
queueing a deployment.

## 1. Repository and pipeline

1. Import or push the repository into Azure Repos.
2. Create one YAML pipeline with `/azure-pipelines.yml` at the repository root.
3. Confirm the organization has at least one Microsoft-hosted parallel job available before the
   first validation run. One slot is sufficient; the independent validation jobs can serialize.
4. Authorize only this pipeline to the variable groups, service connections, Environments, and
   private agent pools listed below; do not enable blanket access for all pipelines.
5. Add branch policies to `main` and `develop`: PR review, successful build validation, resolved
   comments, and restricted direct pushes. Add a Branch control check to the production
   Environments that accepts only the protected `main` branch.

The YAML triggers CI on both `main` and `develop`. Azure Repos Git does not use a YAML `pr:`
trigger, so required PR validation must be configured as a build-validation branch policy. The
production stage has a runtime guard requiring a non-PR `refs/heads/main` build; retain the
production Environment's Branch control check as independently administered defense in depth.

## 2. Remote Terraform state

Create the backend outside this application Terraform root, using an approved bootstrap process:

- one Azure Storage account and private container suitable for encrypted, versioned Terraform
  state;
- narrow data-plane RBAC for the plan/apply identities;
- connectivity from Microsoft-hosted agents, or move the affected jobs to an approved private
  pool if the backend is private;
- lifecycle, recovery, logging, and break-glass controls appropriate for sensitive state.

The pipeline uses these independent state keys:

| Environment | State key |
|---|---|
| Development | `txhub-dev.tfstate` |
| Production | `txhub-prod.tfstate` |

Terraform plans and state contain the bootstrap PostgreSQL password. Treat state and binary
plan artifacts as secrets, restrict their readers, use short retention, and never publish them
to a public build feed.

## 3. Variable groups

Create two groups with these exact names:

- `txhub-dev`
- `txhub-prod`

Define every variable below in both groups with environment-specific values:

| Variable | Secret | Purpose |
|---|---:|---|
| `AZURE_SUBSCRIPTION_ID` | No | Target subscription passed to Terraform. It must match the service connection scope. |
| `ADMINISTRATOR_OBJECT_ID` | No | Entra object ID receiving Key Vault bootstrap administration. Normally use the apply service principal object ID or an approved deployment-admin group that includes it. The executing identities still need the data-plane rights required for Terraform refresh/apply and `az keyvault secret show`. |
| `DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID` | No | Existing Databricks account service-principal application ID used as the per-environment Lakeflow job `run_as` identity. Do not use the bundle deployer's identity. |
| `POSTGRES_ADMIN_PASSWORD` | Yes | Bootstrap database administrator password; Terraform requires at least 16 characters. Prefer an Azure Key Vault-linked variable group. |
| `TF_BACKEND_RESOURCE_GROUP` | No | Resource group containing the pre-created state account. |
| `TF_BACKEND_STORAGE_ACCOUNT` | No | State storage account name. |
| `TF_BACKEND_CONTAINER` | No | State blob container name. |

Authorize the YAML pipeline to each group. Add approvals/checks to the production group when
required by policy. Do not put secrets in `.tfvars`, repository variables, command arguments,
or checked-in backend configuration.

The YAML passes only `environment`, `api_image`, and the four `TF_VAR_*` values above.
Remaining Terraform inputs use checked-in defaults, including `southafricanorth`, default
principal names, non-overlapping `10.42.0.0/20` development and `10.52.0.0/20` production
CIDRs, and private-load-balancer Container Apps ingress. Extend the reviewed pipeline inputs
before using a different landing-zone configuration; editing an example `.tfvars` file alone
will not change the pipeline deployment.

## 4. Workload-identity service connections

Create four Azure Resource Manager service connections with workload identity federation and
these exact names:

| Environment | Plan/read connection | Apply/write connection |
|---|---|---|
| Development | `txhub-dev-plan` | `txhub-dev-apply` |
| Production | `txhub-prod-plan` | `txhub-prod-apply` |

Scope each connection to its intended subscription/environment and grant access only to this
pipeline. Do not use client secrets or a long-lived Databricks token.

Build custom roles where the landing zone supports them; otherwise select the narrowest built-in
roles that cover these operations. Validate the effective actions with a dry run rather than
assuming a broad role is required.

### Plan/read identity capabilities

- authenticate to the Azure Storage backend through Entra ID, read/lock/update its environment
  state as required by Terraform, and refresh the target resources;
- read Azure resources referenced by the AzureRM plan;
- read the deployed Databricks workspace/Unity Catalog objects and run live bundle validation
  without deployment permission after foundation creation;
- read any Key Vault data needed by provider state refresh without exposing secret values in
  logs.

### Apply/write identity capabilities

- all backend/state access required to apply the saved plan;
- create the application resource group on the first run and manage the resources declared in
  `infrastructure/terraform/azure`;
- create the declared Azure role assignments at their exact scopes;
- create/read the separate migration URL and generated API/publisher role secrets; use the
  privileged URL only for release-time schema changes and the role passwords only to configure
  least-privilege logins;
- push the reviewed image to the environment ACR;
- administer the Terraform-declared workspace/catalog objects and deploy the Databricks bundle;
- grant the existing `DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID` its declared catalog, schema, and
  Volume rights and configure it as the bundle job `run_as` identity;
- obtain an Azure CLI token accepted by the Databricks workspace.

`ADMINISTRATOR_OBJECT_ID` must name the object receiving the Terraform-created Key Vault
Administrator assignment. The normal bootstrap choice is the environment apply service
principal object ID; an approved deployment-admin group is also valid if membership and
propagation are verified. If plan and apply use separate identities, grant each only the Key
Vault read/data actions its Terraform refresh or pipeline steps actually require.

Because the first apply creates the resource group and role assignments, its identity needs
appropriate subscription-scope resource-group creation and RBAC-write capability. Do not grant
subscription Owner merely for convenience; use landing-zone roles/custom roles and review the
Terraform plan.

## 5. Protected Environments and checks

Create all four Environments with exact names:

| Environment | Used by |
|---|---|
| `txhub-dev-foundation` | Apply the checksum-bound development foundation plan on a hosted agent. |
| `txhub-dev-release` | Publish the development image on a hosted agent, then apply the release, migrate PostgreSQL, and deploy the bundle on the development private agent. |
| `txhub-prod-foundation` | Apply the checksum-bound production foundation plan. |
| `txhub-prod-release` | Publish the production image on a hosted agent, then apply the release, migrate PostgreSQL, and deploy the bundle on the production private agent. |

Configure approvals and checks in Azure DevOps, outside YAML, so a pull request cannot remove
its own gate. Production requires named approvers and Branch control for protected `main`.
Configure an exclusive-lock check on every Environment; the YAML's top-level
`lockBehavior: sequential` then serializes competing runs. Add business-hours and connected
variable-group/service-connection checks where policy requires them. Apply policy-required
checks to development as well.

Plan stages are intentionally not deployment jobs. Review the foundation plan before approving
`-foundation`. The first `-release` evaluation protects image publication after live bundle
validation; review the release candidate and scans there. Image publication then produces the
digest used by `PlanRelease`; review that restricted plan before the second `-release`
evaluation allows final deployment. Apply verifies each plan's checksum and source commit, so a
changed plan must be queued again rather than substituted at approval time.

## 6. Private Linux agent pools

Create two self-hosted pools with exact names and environment-specific routing:

| Pool | Required network |
|---|---|
| `txhub-dev-private-agents` | Development VNet/private DNS, default `10.42.0.0/20` |
| `txhub-prod-private-agents` | Production VNet/private DNS, default `10.52.0.0/20` |

The checked-in installer scripts download Linux AMD64 binaries, so use supported x86-64 Linux
agents unless the scripts are deliberately extended and reviewed. Every eligible agent must
advertise the custom capability `txhubToolchain=2026.07.20`; the YAML also demands
`Agent.OS=Linux`. Build the pool from a versioned, hardened image and replace it through a
reviewed image pipeline rather than installing an undocumented workstation by hand.

Each agent needs:

- Azure Pipelines agent, Bash, Azure CLI, Python 3.12.13 with `venv`, `curl`, `unzip`, `gzip`,
  `sha256sum`, CA certificates, and Git/checkout support;
- `python` resolving to Python 3.12.13, which the pipeline verifies before migration work;
- outbound HTTPS to the Azure DevOps service/artifact endpoints, Azure Resource Manager, Entra,
  the Terraform state endpoint, Key Vault, Azure Databricks control plane/workspace, HashiCorp
  and Databricks CLI/provider release endpoints, and PyPI—or approved internal mirrors for all
  downloaded dependencies;
- private DNS and routed TCP connectivity to Azure Database for PostgreSQL on port 5432;
- DNS and HTTPS reachability to the internal Container Apps FQDN for `/health/ready`;
- access to any enterprise proxy/CA configuration without disabling TLS verification.

The current private-agent stages install Terraform and the Databricks CLI with pinned SHA-256
checksums, create a temporary Python virtual environment, install hash-locked runtime
dependencies, invoke the checked-out API migration code through `PYTHONPATH`, apply
Alembic/serving SQL before the image traffic shift, deploy the bundle, and run private readiness,
live-image, and unauthenticated-access checks. Docker is not required on these private pools by
the current YAML; image build and protected image publication run on Microsoft-hosted Ubuntu
24.04 agents. If ACR, state, Key Vault, or Databricks public paths are later disabled, move every
affected hosted job to its environment's network-approved pool and update the YAML.

## 7. Databricks and database prerequisites

Before a release deployment, confirm:

- an Azure Databricks account and regional Unity Catalog metastore exist;
- the plan connection can read/validate the target workspace and the apply connection can
  create/manage the Terraform-declared objects and deploy the bundle;
- `DATABRICKS_RUNTIME_SERVICE_PRINCIPAL_ID` identifies an existing account service principal
  assigned to the target workspace and permitted to run the deployed resources;
- the private agent can resolve/reach the private PostgreSQL server and Key Vault;
- the intended Databricks runtime identity and database publisher role are separated from the
  deployment identity;
- the JDBC driver, environment-isolated Unity Catalog JDBC connection
  (`txhub_dev_postgres_jdbc` or `txhub_prod_postgres_jdbc`), secrets, and narrow publisher
  grants are prepared before the first `refresh_and_publish` run.

The bundle deployment itself does not execute the refresh job. Its `02:15
Africa/Johannesburg` schedule is `PAUSED` in both `dev` and `prod`, so connection bootstrap and a
controlled canary can happen before recurring writes.

## 8. Safe first-run sequence

1. Queue the pipeline with `deployDevelopment=false` and `deployProduction=false`. This runs
   lint/tests, Terraform validation plus an advisory full Checkov report, the build-once
   PostgreSQL/API Compose smoke test, enforced Trivy image/source-tree scanning, SBOM generation,
   and release packaging only. It does not provision cloud resources. The YAML omits both
   deployment templates at compile time in this mode, so validation does not require deployment
   variable groups, service connections, Environments, or private agent pools.
2. Review and fix every validation failure. Confirm the release artifact is restricted and the
   state, identities, variable group, Environments, and private network are ready.
3. Queue with `deployDevelopment=true` and `deployProduction=false`. The pipeline creates and
   applies a foundation plan, validates the bundle against the new workspace, enters the
   protected release Environment to push the exact build-once image, creates/applies a
   digest-bound release plan, runs database migrations, deploys the paused bundle, and verifies
   readiness from the development private pool.
4. Bootstrap the Unity Catalog JDBC connection/grants, upload a reviewed driver, and run one
   bounded development canary manually. Reconcile Bronze/Silver/Gold/projection/API results and
   prove alert routing.
5. Keep production disabled until production approvals, landing-zone controls, restore/replay,
   security, capacity, and operational evidence are approved.
6. Queue `deployProduction=true` only for an approved release. The YAML deliberately enables
   and verifies `dev` first, then promotes the same release candidate and image content through
   the production gates. This is true even when `deployDevelopment` is left `false`.

There is no destroy path in this pipeline. Rollback is a new reviewed plan or a previous
immutable image/bundle release, not `terraform destroy`.

## 9. Pipeline stage sequence

For each enabled environment, the template runs:

```text
Validate
  -> PlanFoundation_<env>
  -> ApplyFoundation_<env>       (-foundation Environment)
  -> ValidateBundle_<env>        (live workspace validation)
  -> PublishImage_<env>          (-release Environment, hosted agent)
  -> PlanRelease_<env>
  -> DeployRelease_<env>         (-release Environment, private agent)
  -> Verify_<env>                (private agent)
```

Production depends on `Verify_dev`, so a failed development deployment cannot be promoted. The
foundation plan preserves the currently deployed image (empty on a first run), while the
release plan records the newly pushed immutable ACR digest. Both plans are bound to the same
source commit and verified before apply. Top-level `lockBehavior: sequential`, environment
exclusive-lock checks, explicit stage timeouts, and Terraform `-lock-timeout=5m` prevent
overlapping promotions from silently racing.

## 10. Go-live checks

- Verify `enable_vnet_ingress=true` is compatible with private-agent DNS/routing to the
  Container Apps environment's private load balancer and the intended gateway path.
- Confirm the live ARM image equals Terraform's digest-pinned value, health succeeds privately,
  unauthenticated data access returns `401`, migrations are at head, and the bundle schedule
  remains paused.
- Prove one valid, duplicate, and invalid source record through the Databricks canary; reconcile
  Gold, PostgreSQL, and API values.
- Prove both customer-scoped and cross-customer authorization, including negative tests, before
  any customer-facing exposure.
- Integrate APIM/WAF, private endpoints/DNS, controlled egress, monitoring/alerts, policy/SIEM,
  and recovery controls required by the landing zone.
- Record the Azure Repos commit, Pipeline run, plan checksums, ACR digest, Terraform state key,
  bundle target/resource IDs, migration revision, approvals, and test evidence.

See [deployment-guide.md](deployment-guide.md) for the full production-readiness and promotion
contract.
