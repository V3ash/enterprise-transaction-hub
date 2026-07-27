# Interview demo runbook

## Purpose and boundary

The interview demo is a short-lived, public deployment of the Transaction Query API. It proves
that the tested container can be delivered to Azure, exposes Swagger, and lets an interviewer
query synthetic transactions representing two mock source systems.

It is not the production data platform. The demo substitutes ephemeral SQLite and development
authentication for private PostgreSQL and Microsoft Entra ID, and it does not provision or run
Databricks. The ordinary pipeline still tests the normalization, categorization, deduplication,
database, API, security-scan, and infrastructure contracts before the demo stage can run.

```mermaid
flowchart LR
    AZDO["Azure DevOps\nmain + approval"] --> GATES["Tests + scans + SBOM"]
    GATES --> ACR["Azure Container Registry\nBasic"]
    ACR --> ACA["Azure Container Apps\nConsumption, 0-1 replicas"]
    ACA --> API["FastAPI + Swagger"]
    API --> DATA["Ephemeral SQLite\n10 synthetic transactions\nsource_a + source_b"]
    USER["Interview browser"] -->|"HTTPS"| API
```

## One-time Azure and Azure DevOps setup

Use a non-production Azure subscription. These steps require no application secret or database
password.

1. Register `Microsoft.App`, `Microsoft.ContainerRegistry`, `Microsoft.ManagedIdentity`, and
   `Microsoft.OperationalInsights` in the subscription.
2. Validate a child-resource region accepted by the subscription with `az deployment group
   validate` against `infrastructure/bicep/demo/foundation.bicep`. The checked-in portfolio
   default is `southafricanorth`. Create resource group `rg-txhub-demo`; its metadata location
   does not constrain the child-resource region. The pipeline requires the group to exist so its
   identity can remain resource-group scoped.
3. Create an Azure Resource Manager workload-identity service connection named `txhub-demo`.
   Scope it to `rg-txhub-demo`, authorize only this pipeline (do not enable access for all
   pipelines), and grant its identity:
   - `Contributor` on the resource group for resource deployment;
   - `Role Based Access Control Administrator` on the resource group, with an Azure RBAC
     delegation condition allowing only the `AcrPull` role to service-principal identities, so
     Bicep can grant the Container App pull identity access to the newly created registry;
   - `AcrPush` on the resource group so the pipeline can publish the validated image.
4. On the `txhub-demo` service connection, add a manual approval and a branch-control check that
   permits only `refs/heads/main`. These checks protect the credential even if a feature branch
   tries to reference it from a different job.
5. Create an Azure DevOps Environment named `txhub-demo`. Add a separate manual approval, an
   exclusive lock, and a branch-control check that permits only `refs/heads/main`.
6. Ensure the existing pipeline points to `azure-pipelines.yml` and is authorized to use the
   service connection and Environment.

The pipeline also enforces `main` and rejects pull-request deployment at runtime. The service
connection and Environment checks are independently configured controls that YAML cannot
silently remove.

## Deploy

Merge the demo change through a pull request. Then manually run the main pipeline from `main`
with:

| Parameter | Value |
|---|---|
| `deployDemo` | `true` |
| `demoLocation` | `southafricanorth`, or another region that passed subscription preflight |
| `deployDevelopment` | `false` |
| `deployProduction` | `false` |

After the normal tests and security gates pass, approve `txhub-demo`. The deployment:

1. validates the exact release artifact and Bicep definitions;
2. validates and applies the Bicep foundation;
3. loads the already tested container image and pushes it to ACR;
4. resolves and deploys the immutable image digest;
5. waits through any scale-from-zero cold start;
6. verifies health, Swagger, seven customer-1001 records, both sources, development identity,
   and the exact live image digest; and
7. publishes `verified-demo-evidence` containing the URL and JSON responses.

The deployment tags every resource as synthetic interview data with an expiry seven days after
the pipeline run. A tag is a reminder, not an automatic deletion mechanism.

## Five-minute live demonstration

Warm the endpoint five minutes before the interview by opening the Swagger URL from the
pipeline artifact.

1. Open `/docs` and explain the API contract.
2. Call `/api/v1/transactions?customer_id=customer-1001&page_size=100` to show the combined
   customer view.
3. Call `/api/v1/transactions/summary?group_by=source` to show `source_a` and `source_b`.
4. Call `/api/v1/transactions/summary?group_by=category` to show currency-safe aggregation.
5. Call `/api/v1/auth/me`, then use the command below to explain customer-scoped authorization.
   The custom development header is intentionally not part of the public Swagger contract.

   ```bash
   curl -H "X-Dev-Customer-IDs: customer-1001" \
     "${API_URL}/api/v1/transactions?customer_id=customer-1001"
   ```

6. Return to Azure DevOps and show the linked change, approvals, test evidence, vulnerability
   report, SBOM, immutable digest, and deployment evidence.

Be precise in the narrative: the live demo exercises the API serving slice. The CI tests prove
the two-source transformation and quality logic; Databricks is part of the full target
architecture but is not running in the low-cost demo.

## Cost and cleanup

Container Apps can scale to zero, but Basic ACR and Log Analytics remain provisioned and may
incur charges. Delete the dedicated resource group immediately after the interview or rehearsal:

```bash
az group delete --name rg-txhub-demo --yes --no-wait
```

Confirm the resource group is gone in the Azure portal. The deletion removes the demo and its
deployment history; retain the Azure DevOps pipeline evidence if it is needed for the portfolio.

## Troubleshooting

- **Provider not registered:** register the namespace shown in the pipeline error, wait for
  `Registered`, then rerun.
- **Region not accepting new customers:** run Azure deployment validation for another approved
  region, set `demoLocation` to the successful region, and rerun. Resource group location does
  not force the same location for these child resources.
- **ACR push denied:** verify the `txhub-demo` workload identity has `AcrPush` at resource-group
  scope and that the service connection is authorized for the pipeline.
- **Role assignment denied:** grant `Role Based Access Control Administrator` at resource-group
  scope; `Contributor` alone cannot create role assignments.
- **First request is slow:** scale-to-zero creates a cold start. Warm `/health/ready` before the
  interview; the pipeline verification already retries for up to five minutes.
- **Data resets:** this is expected. SQLite is replica-local and the same ten repeatable
  synthetic records are recreated after a restart.
