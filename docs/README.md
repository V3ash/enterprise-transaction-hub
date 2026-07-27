# Enterprise Transaction Hub documentation

## The journey in one sentence

The Enterprise Transaction Hub turns transactions from different source systems into one trusted,
explainable customer view, while Azure DevOps makes every change reviewed, tested, approved, and
traceable from business request to running service.

```mermaid
flowchart LR
    B["Business defines the outcome"] --> D["Data team defines trusted data"]
    D --> P["DevOps builds the secure runway"]
    P --> Q{"Quality and security gates"}
    Q -->|"Failed"| F["Fix, quarantine, or replay"]
    Q -->|"Passed"| A["People approve promotion"]
    A --> O["Operate, measure, and improve"]
    O --> B
```

## Choose your journey

- **Business stakeholders:** [requirements, outcomes, and quality attributes](requirements.md)
- **Solution architects:** [architecture and trust boundaries](architecture.md)
- **Database and data teams:** [new source database onboarding](source-onboarding.md)
- **Delivery leads:** [Epic, backlog, sprints, and environment gates](azure-devops-project-plan.md)
- **Infrastructure and DevOps:** [identities, service connections, agents, and safe setup](azure-devops-setup.md)
- **Interview demonstration:** [lightweight deployment, narrative, evidence, and cleanup](interview-demo.md)
- **Service operations:** [monitoring, incidents, replay, recovery, and rollback](operational-runbook.md)

## Current delivery status

| Scope | Status |
|---|---|
| Local transaction API, mock-source contracts, tests, Docker, and CI controls | Implemented |
| Lightweight Azure interview deployment and enterprise Azure infrastructure | IaC foundation |
| Live Azure deployment evidence | Pending approved cloud setup and pipeline run |
| UAT, PreProduction, AWS parity, and bank production onboarding | Planned |

This directory describes the production reference architecture for the Transaction Aggregation API. The executable repository is deliberately portable: Docker Compose uses PostgreSQL for local development, while the Azure production profile uses Azure Event Hubs, ADLS Gen2, Azure Databricks, Delta Lake, Unity Catalog, Lakeflow, Azure Container Apps, API Management, Microsoft Entra ID, Key Vault, Private Link, Azure Monitor, and Azure DevOps.

The implemented API enforces customer entitlements from Entra `customer_id`/`customer_ids`
claims (or the privileged `Transactions.Read.All` role), returns non-enumerating authorization
failures, and includes explicit snake-case freshness metadata backed by a last-successful
projection watermark on summary/category responses.

The documents separate three things that are easy to confuse:

- **Runnable local implementation:** the code and Docker path a reviewer can run without an Azure subscription.
- **Deployable cloud foundation:** infrastructure represented in repository IaC and CI/CD.
- **Production reference profile:** account-, region-, quota-, DNS-, and SKU-dependent controls that must be validated in the target Azure landing zone before enabling them.

## Reading order

1. [Architecture overview](architecture.md) — boundaries, data flows, contracts, and deployment topology.
2. [Requirements and quality attributes](requirements.md) — functional scope, SLOs, RPO/RTO, and acceptance criteria.
3. [Architecture decisions](adrs.md) — the principal choices and their trade-offs.
4. [Threat model](threat-model.md) — assets, trust boundaries, abuse cases, and controls.
5. [Source onboarding](source-onboarding.md) — HCS/cloud, VM, identity, and database-source approval journey.
6. [Azure DevOps project plan](azure-devops-project-plan.md) — one Epic, Features, User Stories, dated Sprints, environment gates, and planning controls.
7. [Azure DevOps setup](azure-devops-setup.md) — exact pipeline resources, identities, permissions, private agents, and safe first run.
8. [Interview demo runbook](interview-demo.md) — lightweight Azure setup, live narrative, evidence, and cleanup.
9. [Deployment guide](deployment-guide.md) — environment promotion and production readiness gates.
10. [Test strategy](test-strategy.md) — test pyramid, data-quality checks, resilience tests, and release evidence.
11. [Operational runbook](operational-runbook.md) — alerts, triage, recovery, replay, and rollback.
12. [Cost and resilience](cost-resilience.md) — scaling levers, failure modes, and recovery choices.
13. [AWS portability mapping](aws-portability.md) — equivalent capabilities and migration seams.

## Status vocabulary

| Label | Meaning |
|---|---|
| Implemented | Present and runnable in this repository. |
| IaC foundation | Represented in infrastructure code, but still requires a valid Azure account, permissions, supported region, and configuration. |
| Production profile | Recommended target-state control; not claimed as deployed by this repository. |

## Authoritative references

Service behavior and availability change over time. Validate the selected region and SKU before deployment. The design is grounded in the official documentation for [Azure Event Hubs Capture](https://learn.microsoft.com/azure/event-hubs/event-hubs-capture-enable-through-portal), [ADLS Gen2 hierarchical namespaces](https://learn.microsoft.com/azure/storage/blobs/data-lake-storage-namespace), [Azure Storage private endpoints](https://learn.microsoft.com/azure/storage/common/storage-private-endpoints), [Unity Catalog governance](https://learn.microsoft.com/azure/databricks/data-governance/), [managed identities for Unity Catalog storage](https://learn.microsoft.com/azure/databricks/connect/unity-catalog/cloud-storage/azure-managed-identities), [Lakeflow pipelines with Unity Catalog](https://learn.microsoft.com/azure/databricks/ldp/unity-catalog), [Azure Databricks Private Link](https://learn.microsoft.com/azure/databricks/security/network/concepts/private-link), [Declarative Automation Bundles](https://learn.microsoft.com/azure/databricks/dev-tools/bundles/), [Container Apps managed identities](https://learn.microsoft.com/azure/container-apps/managed-identity), [API Management token validation](https://learn.microsoft.com/azure/api-management/validate-jwt-policy), [Azure Pipelines workload identity service connections](https://learn.microsoft.com/azure/devops/pipelines/release/configure-workload-identity), and [Azure Pipelines approvals and checks](https://learn.microsoft.com/azure/devops/pipelines/process/approvals).
