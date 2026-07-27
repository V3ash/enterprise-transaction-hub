# Azure platform deployment

This Terraform root provisions the Azure foundation and Unity Catalog namespace for the transaction data product. It intentionally assumes that the Azure subscription, Entra groups, Databricks account, and Unity Catalog metastore already exist; those are enterprise landing-zone concerns with different ownership and lifecycle.

## Authentication

Use Azure CLI locally and workload-identity federation in CI. Do not create long-lived client secrets. The Databricks provider uses the deployed workspace and Azure identity; the required `databricks_runtime_principal` is a separate existing account service principal used by bundle `run_as`. Store Terraform state in an encrypted Azure Storage backend with locking and restricted RBAC; the bootstrap PostgreSQL password and generated database-role credentials make state sensitive.

## Deploy

```bash
az login
az account set --subscription <subscription-id>
export TF_VAR_postgres_admin_password='<secret-from-a-password-manager>'
export TF_VAR_databricks_runtime_principal='<runtime-service-principal-application-id>'
terraform init -backend-config=backend.hcl
terraform fmt -check
terraform validate
terraform plan -var-file=environments/dev.tfvars -out=tfplan
terraform apply tfplan
```

The first apply should leave `api_image` empty. Build and push the API image, then apply again with an immutable digest. The gated release migration uses `migration-database-url` to create least-privilege `txhub_api` and `txhub_publisher` roles; the Container App receives only the read-only API URL. Deploy the Databricks bundle from `../../../databricks` after the catalog, Volumes, runtime grants, and workspace assignment exist.

## Production hardening boundary

The sample creates non-overlapping environment VNets, VNet-injected Databricks compute with no public cluster IPs, private PostgreSQL, a private-load-balancer Container Apps environment with private DNS, managed identities, Unity Catalog, RBAC-enabled Key Vault, and non-local authentication for Event Hubs. A regulated production landing zone should additionally supply private endpoints and DNS for workspace front-end access, ADLS, Key Vault, Event Hubs and ACR; an egress firewall/NAT policy; API Management with WAF; Defender; Azure Policy assignments; and central SIEM routing. These shared controls are documented in `docs/deployment-guide.md` rather than silently created inside an application resource group.
