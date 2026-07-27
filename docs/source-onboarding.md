# Cloud, HCS, VM, and database-source onboarding

This guide separates four decisions that are often collapsed into a single request:

1. **Cloud-provider approval** establishes whether the bank may depend on a provider and under
   which legal, regulatory, data, resilience, concentration, and exit conditions.
2. **Platform-boundary approval** creates the governed organization/VDC or subscription/resource
   hierarchy, identity, network, logging, key-management, policy, cost, and operational boundary.
3. **Workload/source approval** proves that this Transaction Hub use case and each database source
   comply with that boundary and its data contract.
4. **Compute-asset registration** places a VM, managed job, or private agent under CMDB,
   ownership, hardening, patching, EDR, vulnerability, SIEM, recovery, and support controls.

AD domain join is only one possible compute control. It does not approve a cloud provider,
establish a landing zone, authorize a data source, or make a workload trusted.

## Does a Huawei Cloud Stack VM need domain join?

HCS here means **Huawei Cloud Stack**. There is no inherent Huawei Cloud Stack requirement to join
an Elastic Cloud Server (ECS), private agent, or source-adapter VM to Active Directory. The bank's
guest-OS build standard and the workload's authentication dependencies decide.

Keep four identity planes separate:

1. **ManageOne organization and service-management authorization:** tenant, VDC, resource
   space/set, catalog, quota, approval, and operational roles control who may request and operate
   services. Exact terms vary by the installed HCS release.
2. **HCS IAM/API authorization:** users, groups, roles/policies, agencies, and supported temporary
   credentials control access to HCS service APIs. ManageOne can integrate with enterprise
   LDAP/SSO; this does not domain-join an ECS guest operating system.
3. **Guest operating-system identity:** local/PAM/SSH or Windows/Linux AD membership controls who
   may sign in to and administer the operating system.
4. **Application and data-plane identity:** the adapter process, database reader, landing
   publisher, and checkpoint writer use named, non-interactive identities with only their required
   permissions. Placement in a VDC does not automatically give an ECS application credentials.

| Requirement | Domain join decision |
|---|---|
| Huawei Cloud Stack ECS provisioned in an approved ManageOne VDC/resource space | Not technically required |
| Azure DevOps agent service account and pool enrollment | Not technically required unless the agent service is deliberately run as a domain account |
| Azure service connection/workload identity used by a pipeline job | Does not require guest AD join |
| HCS IAM/API access used by the workload | Does not require guest AD join |
| Database-native user, certificate, OAuth, or other workload authentication | Does not require guest AD join |
| Private DNS, routes, firewall, EDR, SIEM, patching, backup, or CMDB | Required controls, but not reasons to domain join |
| Human SSH administration through a controlled bastion/PAM path | Usually not required; follow HCS administration policy |
| Kerberos/NTLM, Windows Integrated Authentication, LDAP, a domain service account, or UNC share | Usually required unless the dependency is redesigned |
| Mandatory Group Policy/server baseline in the HCS control standard | Required unless security approves an equivalent-control exception |

For this solution's preferred private Linux agent or managed source-adapter job, use a dedicated
non-interactive workload identity and controlled PAM/bastion administration. Domain join only
after the owner names the dependency and security confirms that the additional AD trust path and
lateral-movement exposure are justified.

Whether joined or not, register the compute in the bank's:

- CMDB/asset inventory with service, technical, business, data, and on-call owners;
- hardened-image, patching, EDR, vulnerability, configuration-drift, and certificate processes;
- network zone, private DNS/IPAM, ingress/egress allowlist, flow-log, and firewall controls;
- PAM/bastion/break-glass, local-account rotation, and administrative-session audit controls;
- centralized application, OS, identity, and database logging; HCS ManageOne/IAM/platform activity;
  separate Azure activity for Azure-side resources; and SIEM correlation across the service;
- capacity, backup/rebuild, recovery, incident, evidence-retention, and decommissioning processes.

## How banks onboard a cloud provider

First document the actual HCS operating model: bank-owned/on-premises, partner-managed,
Huawei-operated or remotely supported, or federated with an external cloud. Assign responsibility
for every management, infrastructure, security, data, and support plane. Outsourcing, offshoring,
regulator-access, concentration, and exit assessments depend on who operates each plane, where
data and telemetry reside, and what vendor or partner access exists. HCS must not automatically be
treated as equivalent to onboarding a public-cloud provider.

The exact committees and artefacts vary, but the control journey is broadly consistent:

1. **Operating-model classification:** record ownership, physical location, operator, remote
   support, data/telemetry flow, fourth parties, and contractual boundary for every platform plane.
2. **Strategy and materiality:** identify services, critical operations, data classes, countries,
   business value, risk appetite, substitutability, and provider/region concentration.
3. **Due diligence:** assess financial viability, security/control assurance, operational history,
   fourth parties, data locations, sovereign/legal exposure, incident response, resilience, and
   skills/support capability. Certifications inform the review but do not replace it.
4. **Legal and regulatory:** establish outsourcing classification and notifications/approvals;
   contract audit and information rights, breach notification, regulator access, data use and
   return/deletion, subcontractor change, service levels, BCP/DR, termination assistance, and
   exit obligations.
5. **Governed platform boundary:** establish resource hierarchy, identity federation, policy,
   approved locations/services, private connectivity, DNS, egress, encryption/key ownership,
   security tooling, logging/SIEM, budgets, tags, quotas, and Infrastructure as Code vending.
   Map this separately for each platform: HCS uses its ManageOne organization/tenant/VDC/catalog
   and HCS IAM/VPC constructs; Azure uses management groups, subscriptions/resource groups,
   Microsoft Entra, Azure Policy, VNet/Private Link, and Azure security controls.
6. **Operating model:** name platform, security, network, identity, FinOps, service, incident,
   recovery, vendor-management, audit, and risk owners. Define evidence, escalation, and exception
   lifecycles.
7. **Control validation:** test allowed and denied access, private routing/DNS, key/credential
   rotation, monitoring, restore/failover, provider outage, incident notification, data export,
   and exit/repatriation before a critical workload relies on the platform.
8. **Bounded workload pilot:** deploy synthetic/non-production data first, reconcile results,
   measure service and cost, review threats, and retain the evidence behind an approval gate.
9. **Controlled scale and continuous oversight:** onboard workloads by classification and
   criticality; maintain the third-party register/dependency map, assurance reviews, incidents,
   concentration measures, resilience tests, changes, exceptions, and exit readiness.

### Huawei Cloud Stack-specific platform gates

When the provider is Huawei Cloud Stack, the bank usually adds these platform-level checks before
allowing business workloads:

- approve the exact HCS architecture, release, hardware compatibility, support lifecycle,
  licensing, patch/upgrade path, security advisories, image provenance, firmware/software supply
  chain, vendor/subcontractor access, remote-support path, telemetry, and data-export behavior;
- define operational responsibility across Huawei/partner and bank teams for ManageOne,
  FusionSphere/OpenStack, compute, storage, SDN, IAM, PKI, DNS/NTP, backup/DR, monitoring, capacity,
  incident response, vulnerability remediation, change windows, and evidence;
- map the organization into ManageOne tenants, VDCs, resource spaces/sets (using the exact terms
  in the installed release), user groups, roles, policies, quotas, service-catalog approvals, and
  separation of platform administration, security, audit, workload operations, and application
  ownership;
- integrate enterprise LDAP/SSO for ManageOne users where approved, while retaining controlled
  emergency local access; separately define guest OS and workload identities;
- establish resource pools/availability zones, VPC/VRF segmentation, security groups, north-south
  and east-west inspection, enterprise DNS/NTP/PKI, egress allowlists, bastion/PAM, and connections
  to on-premises and other clouds;
- forward ManageOne/IAM, platform, administrator, network, host, ECS, database, and application
  activity to the bank SIEM with tested alert ownership and time synchronization;
- publish hardened, signed golden images with EDR, configuration, vulnerability, patch, backup,
  certificate, and decommissioning controls; prevent arbitrary images and uncontrolled public IPs;
- prove platform and workload backup/restore, site failure, management-plane failure, capacity
  exhaustion, privileged-access revocation, vendor-access removal, upgrade rollback, data export,
  and exit/rebuild through a non-production pilot.

Huawei documents ManageOne as the unified service/operations layer for HCS, while HCS IAM provides
authentication and API authorization capabilities. See the
[Huawei Cloud Stack product architecture](https://support.huawei.com/enterprise/en/doc/EDOC1100328014/458a5ef0/product-architecture),
[authorization management](https://support.huawei.com/enterprise/en/doc/EDOC1100405706/1265bf73/authorization-management),
the [HCS IAM description](https://support.huawei.com/enterprise/en/doc/EDOC1100327175/6175bf13/iam),
and [ManageOne user/LDAP management](https://support.huawei.com/enterprise/en/doc/EDOC1100268259/961b771a/user-management).

For South African financial institutions, Legal, Compliance, Risk, and the accountable regulated
entity must determine which PA, FSCA, SARB, POPIA, sector, outsourcing, cloud, and data-offshoring
requirements apply to the specific HCS operating arrangement. The
[PA/FSCA Joint Communication 2 of 2025](https://www.resbank.co.za/content/dam/sarb/publications/prudential-authority/pa-public-awareness/covid-19-response/2025/Joint%20Communication%202%20of%202025%20-%20Cloud%20computing%20and%20offshoring%20of%20data.pdf)
is interim cloud/offshoring risk guidance and anticipates a future regulatory instrument; it is not
platform authorization. The
[Basel Committee principles for third-party risk](https://www.bis.org/bcbs/publ/d605.htm) remain a
useful risk reference where Huawei or a partner provides material services or access. For the
separate Azure-side boundary, use the
[Azure landing-zone architecture](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/landing-zone/).
The bank's formal legal, compliance, risk, and supervisory interpretation remains authoritative.

## How one new database source is onboarded

### 1. Intake and authority

Create a disabled source manifest from
[`templates/source-adapter/source-manifest.example.json`](../templates/source-adapter/source-manifest.example.json).
Name the business, database, data, and DevOps owners; change/runbook references; permitted purpose;
customer scope; classification; residency; retention; deletion; freshness; RPO/RTO; volumes; and
cost owner. Approvals remain in the PR, change record, and protected environment—not mutable
manifest flags controlled by the source application.

### 2. Database contract

The database owner supplies a read-only integration view or approved query, stable transaction
identifier, reliable CDC/commit cursor, source timezone/UTC conversion, update/delete semantics,
indexes and query plan, connection/timeout limit, maintenance/failover behavior, control totals,
and backfill/replay process. Prefer CDC LSN/SCN to timestamp polling. If a watermark is necessary,
use a monotonic commit timestamp plus a tie-breaker that makes the composite cursor globally
unique, a finite upper bound, overlap policy, snapshot/isolation analysis, and reconciliation.
The reader must fail on duplicate or non-increasing composite cursors instead of advancing past
rows it cannot address uniquely.

### 3. Data contract

The data and business owners approve field meaning, decimal/currency and UTC rules, schema
versions, stable identity/fingerprint risk, raw-field preservation, masking/tokenization,
categorization, deduplication, corrections/tombstones, quarantine reasons, quality thresholds,
and valid/duplicate/invalid/additive/breaking-change fixtures. For this template, an event ID is
content-addressed from source system, source transaction ID, source schema version, and the raw-row
hash: retries retain their ID while corrections create new observation IDs. `source_changed_at`
records the deterministic source cursor time; the production landing or Lakeflow boundary must
stamp a separate trusted `ingested_at` timestamp.

### 4. Identity and network

DevOps provisions a per-source/per-environment runtime identity, a source role restricted to
`SELECT` on approved objects, private routes/DNS/TLS, explicit egress, restricted immutable
landing and checkpoint paths, and monitoring. Name and test the authentication mechanism for every
runtime and target:

- for an Azure-hosted workload and supported Azure target, use Azure managed identity or Microsoft
  Entra workload identity federation;
- for an HCS workload calling a supported HCS service, use an HCS IAM agency and temporary
  credentials only when the installed HCS release and that service support the mechanism;
- otherwise use a database-native service identity or a rotated certificate/secret delivered at
  runtime from the bank's approved vault (for example, Azure Key Vault on the Azure side).

An HCS ECS does not gain an Azure managed identity merely because it connects to Azure. Use an
approved Entra workload-federation or certificate-based service principal, or an Azure Arc identity
only when Arc has itself been onboarded and approved. Never store or print a DSN, password, token,
raw account identifier, or payload in source, manifests, images, pipeline variables, ordinary
logs, or test evidence.

### 5. Build and test

Copy the source-adapter template and replace its local SQLite/filesystem implementations with the
approved driver, CDC/keyset reader, ADLS/Event Hubs publisher, and leased/ETag checkpoint store.
CI must prove manifest safety, contract compatibility, read-only privileges, parameterized and
bounded extraction, same-cursor ties, finite upper bound, crash/retry ordering, concurrent-run
conflict, poison/quarantine handling, schema drift, replay, mutation/correction semantics,
reconciliation, secret redaction, source-load limits, scans, SBOM, and signed traceability.

### 6. Protected development canary

Keep activation and recurring schedules disabled. Through the private path, process one valid,
one duplicate, and one invalid record; simulate restart after publish; reconcile source count and
amount controls through landing, Bronze, Silver/quarantine, Gold, PostgreSQL, and authorized API;
test alerts, suspension, replay, credential revocation/rotation, and recovery. A green CI build is
evidence, not deployment authorization.

### 7. Activation and operation

Business, database, data, DevOps, security, risk/compliance, and service operations approve the
evidence and change. A protected deployment enables the schedule for the named environment.
Monitor source lag, backlog, volume/amount anomalies, accepted/rejected/duplicate counts, schema
change, checkpoint progress, landing integrity, reconciliation, database load, freshness,
projection lag, incidents, and cost. Reassess any material change to source, data class, identity,
network, region, provider, consumer, retention, or criticality.

## Current repository boundary

The source-adapter template is tested but intentionally not production-deployable as-is. The
current executable Lakeflow pipeline still ingests only Source A JSON Lines and Source B CSV.
Before a real database can be activated, implement and test the production reader, landing or
Event Hubs publisher, durable checkpoint/lease, workload identity, private platform resources,
Lakeflow envelope ingestion, monitoring, and controlled development canary.
