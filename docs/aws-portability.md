# AWS portability mapping

## Portability principle

The solution is portable by **architecture seam**, not by pretending Azure and AWS services are identical. Canonical event contracts, transformation libraries, Delta tables, Spark tests, SQL, containers, OpenAPI, Terraform module interfaces, and OpenTelemetry conventions can transfer. Identity, event semantics, networking, DNS, encryption keys, audit, quotas, resilience, and managed-service configuration must be redesigned and retested.

## Capability mapping

| Azure reference capability | AWS target candidates | Migration note |
|---|---|---|
| Microsoft Entra ID for workforce/workload access | Existing enterprise IdP with IAM Identity Center; IAM roles and OIDC federation for workloads | Recreate group/role mappings, token claims, trust policies, session duration, and break-glass. IAM policies are not mechanical translations of Azure RBAC. |
| Azure Resource Manager / subscriptions / resource groups | AWS Organizations, accounts, organizational units, CloudFormation/Terraform stacks, tags | Prefer account-level environment isolation; translate policy and billing boundaries explicitly. |
| VNet, NSG, Private DNS | VPC, security groups/NACLs, Route 53 private hosted zones and Resolver | Re-plan CIDRs, routing, stateful/stateless rules, endpoint DNS, CI/operator access, and hybrid connectivity. |
| Azure Private Link/private endpoints | AWS PrivateLink interface endpoints and service-specific gateway endpoints | Each Databricks and AWS service path has distinct endpoint/DNS requirements; validate inbound, classic back-end, and serverless outbound separately. |
| Azure Event Hubs | Amazon Kinesis Data Streams **or** Amazon MSK/MSK Serverless | Choose Kinesis for AWS-native stream semantics or MSK where Kafka protocol/ecosystem is a requirement. Re-test partitioning, ordering, consumer offsets, retention, quotas, auth, and failure behavior. |
| Event Hubs Capture to ADLS | Kinesis Data Firehose to S3, or an MSK Connect/custom sink to S3 | There is no universal one-click equivalent across both candidate transports. Preserve replay/control requirements, file format, partitioning, and delivery semantics. |
| ADLS Gen2 | Amazon S3 | Map containers/prefixes, lifecycle, Object Lock/versioning, replication, encryption, access points/endpoints, and request-cost model. Do not assume hierarchical-namespace behavior. |
| Azure Databricks | Databricks on AWS | Spark/Delta/Lakeflow/Databricks SQL concepts transfer, but workspace bootstrap, compute policies, identity, network, storage roots, account APIs, and feature availability differ. |
| Unity Catalog access connector managed identity | Unity Catalog storage credential backed by a cross-account IAM role, plus external location | Recreate least-privilege S3 prefix access and trust/external-ID configuration; keep credentials separate by environment/data domain. |
| Lakeflow Jobs / Declarative Pipelines | Same Databricks capabilities on AWS, subject to region/account availability | Rebind storage/event connections, identities, compute/network config, notifications, and deployment targets; rerun pipeline semantics/performance tests. |
| Databricks SQL | Databricks SQL on AWS | SQL and Gold objects largely transfer; warehouse configuration, auth, networking, cost, and performance need new baselines. |
| Azure Database for PostgreSQL Flexible Server | Amazon RDS for PostgreSQL or Aurora PostgreSQL-compatible | Select based on measured workload/HA needs. Rebuild or replicate the disposable projection; redesign IAM auth, endpoints, backup/PITR, failover, parameter groups, and connection pooling. |
| Azure Container Apps | Amazon ECS on Fargate; App Runner for simpler public services; EKS if platform standard requires Kubernetes | OCI image and app contract transfer. Health, autoscaling, revisions, identity, network, secret injection, ingress, and deployment/rollback resources change. ECS/Fargate is the conservative enterprise mapping here. |
| Azure Container Registry | Amazon ECR | Preserve immutable digest promotion, scanning/SBOM/signing policy, lifecycle, replication, and pull identity. |
| Azure API Management | Amazon API Gateway; optionally AWS WAF and CloudFront at the edge | Translate JWT authorizer, quotas, request policies, private integration, domains/certificates, caching, and observability. WAF remains a separate control. |
| Azure Key Vault | AWS Secrets Manager for secrets; AWS KMS for keys; ACM for supported certificates | Split concerns rather than map every Key Vault object to one service. Redesign grants, rotation, deletion protection, replication, and break-glass. |
| Azure Monitor, Log Analytics, Application Insights | Amazon CloudWatch Logs/Metrics/Alarms, AWS X-Ray or an OpenTelemetry backend | Keep semantic metric/trace names where useful; rewrite collection, queries, retention, alert routing, and cost controls. |
| Azure activity and resource diagnostics | AWS CloudTrail, Config, VPC Flow Logs, service-native audit | Audit coverage and event schemas differ. Build a new control matrix; do not claim parity from forwarding logs. |
| Azure Policy / Defender for Cloud | Organizations SCPs, Control Tower guardrails, AWS Config, Security Hub, GuardDuty and service-specific protection | These overlap rather than correspond one-to-one. Map each control objective and evidence source. |
| Terraform AzureRM/Databricks providers | Terraform AWS/Databricks providers | Reuse module interfaces/naming intent, not provider resources/state. Use a new backend and state; never rewrite Azure state into AWS resources. |

Official starting points: [Databricks on AWS Unity Catalog external locations](https://docs.databricks.com/aws/en/connect/unity-catalog/cloud-storage/s3/), [Databricks on AWS Private Link concepts](https://docs.databricks.com/aws/en/security/network/concepts/privatelink-concepts), [Amazon Kinesis Data Streams](https://docs.aws.amazon.com/streams/latest/dev/introduction.html), [Amazon MSK](https://docs.aws.amazon.com/msk/latest/developerguide/what-is-msk.html), [Amazon S3 data protection](https://docs.aws.amazon.com/AmazonS3/latest/userguide/DataDurability.html), [Amazon ECS on Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate.html), and [API Gateway private integrations](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-private-integration.html).

## Stable interfaces to preserve now

- Cloud-neutral canonical envelope and version policy; no Azure resource IDs or Event Hubs connection strings in business payloads.
- Source adapter interface for checkpoint, fetch, transform, publish, and reconciliation.
- Event transport interface for publish/consume metadata; keep cloud offsets out of domain identity.
- Object-store URI/configuration injected at deployment; transformation code uses catalog table names rather than direct cloud paths where possible.
- Categorization rules and processing metadata stored as governed data, not cloud-service configuration.
- Repository interfaces for analytical query and PostgreSQL projection.
- OCI image, `/health/live`, `/health/ready`, OpenAPI, structured log fields, and OpenTelemetry propagation.
- Environment-neutral quality/reconciliation tests and golden fixtures.
- Terraform module inputs/outputs expressed as capabilities (`event_stream`, `raw_store`, `api_runtime`) with provider implementations isolated.

## Non-portable areas requiring deliberate redesign

### Stream semantics

Event Hubs, Kinesis, and MSK differ in scaling units, partition changes, consumer coordination, offset/checkpoint model, retention, payload limits, authentication, network endpoints, and capture/sink behavior. Select the AWS transport through a workload decision, then rerun duplicate, ordering, replay, skew, failure, and cost tests.

### Identity and authorization

Entra managed identity has no literal IAM equivalent. Use IAM roles with temporary credentials and OIDC federation, and redesign trust policies. If API clients still authenticate through Entra as the enterprise IdP, API Gateway can validate compatible JWTs through the selected authorizer pattern, but claim mapping and application authorization require new security tests.

### Storage semantics and governance

S3 is an object store without the same ADLS Gen2 hierarchical namespace behavior. Delta remains portable at the table-format layer, while filesystem operations, ACL/RBAC, endpoint policy, lifecycle, replication, and request economics change. Unity Catalog on AWS uses IAM-role-backed storage credentials/external locations rather than an Azure Databricks access connector.

### Databricks control plane and networking

Account/workspace bootstrap and Private Link objects are provider-specific. On AWS, plan a customer-managed VPC where required, secure cluster connectivity, VPC endpoints, Route 53 DNS, security groups, S3/STS/stream endpoints, and serverless network connectivity. Treat feature and regional availability as a deployment-time check.

### Resilience

Recalculate RPO/RTO from AWS service behavior. S3 replication, Kinesis/MSK recovery, RDS/Aurora backup/failover, Databricks workspace/catalog recovery, Route 53/API Gateway routing, Secrets Manager/KMS, and artifact replication have independent mechanisms and consistency. An Azure recovery test is not AWS evidence.

## Recommended migration sequence

1. **Inventory and freeze contracts:** record Azure volumes, event semantics, schemas, table versions, identities, grants, SLOs, and control evidence. Remove accidental Azure identifiers from domain contracts.
2. **Create AWS landing zone:** accounts, VPC/DNS/endpoints, federated identity, security logging, KMS/secrets, budgets, CI OIDC, state backend, and break-glass.
3. **Bootstrap Databricks on AWS:** workspaces, Unity Catalog metastore/catalogs, IAM-role storage credentials, S3 locations, compute/network policies, audit and deployment identity.
4. **Prove the data path:** copy a synthetic/approved bounded dataset to S3, deploy transformations, and run identical golden/reconciliation tests.
5. **Choose and prove streaming:** benchmark Kinesis and/or MSK against ordering, throughput, replay, operations, skill, and cost requirements. Implement the transport adapter and dual-publish a non-production canary.
6. **Deploy serving path:** ECR, ECS/Fargate, RDS/Aurora if retained, API Gateway/WAF, identity, private integration, monitoring, and immutable deployment pipeline.
7. **Parallel validation:** reconcile Azure and AWS Gold/projection outputs at named watermarks; run authorization, load, resilience, restore, and cost tests.
8. **Cut over by source/consumer slice:** establish one authoritative ingestion path, drain/checkpoint, switch API routing, monitor, and retain a time-bounded rollback path without dual writes becoming permanent.
9. **Decommission safely:** satisfy retention/residency/audit obligations, revoke cross-cloud credentials and replication, remove routing, and delete Azure resources only through an approved recoverable plan.

## Portability acceptance criteria

AWS portability is demonstrated when identical canonical fixtures produce reconciled silver/Gold outputs; duplicate/replay semantics remain correct; API contracts and customer authorization tests pass; measured latency/freshness/capacity meet the approved AWS targets; audit, secret, private-network, backup/restore, and incident controls have AWS-native evidence; and the achieved RPO/RTO and unit costs are documented. A table of service names alone is not a migration plan.
