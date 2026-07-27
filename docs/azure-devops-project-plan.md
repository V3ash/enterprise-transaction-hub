# Azure DevOps project plan

## Planning intent

This plan turns the Transaction Aggregation API into a visible end-to-end delivery story in
Azure DevOps: business outcome, backlog hierarchy, implementation evidence, immutable release,
and controlled promotion through Development, UAT, PreProduction, and Production.

The planning baseline is 2026-07-22 and uses two-week sprints beginning 2026-07-27. Sprints are
timeboxes; environments are deployment and approval boundaries. Completed repository work must
be linked to its real commit, pull request, test, or design evidence before the corresponding
work item is closed. Do not backdate work or use imported estimates to claim historical velocity.

For this assessment and interview showcase, Azure is the first implemented promotion lane and AWS
initially proves a Development and UAT serving-path deployment plus contract parity. This does not
replace the bank platform decision: Huawei Cloud Stack remains the main bank platform described by
the onboarding guide, and each cloud boundary retains its own approval and operating model. AWS
PreProduction or Production is added only when there is a genuine operating requirement, account
ownership, budget, and support model.

The lifecycle names are business gates, not extra application security modes. Development maps to
the runtime `development` profile, both UAT and PreProduction use the locked-down `staging`
profile with separate infrastructure state and approvals, and Production uses `production`.
The current executable cloud deployment template implements Azure Development and Production;
UAT and PreProduction remain backlog work until their isolated state, Databricks targets,
variable groups, service connections, private agents, and protected Environments are created.

## Single Epic

**Epic title:** Deliver a production-grade multi-cloud Transaction Aggregation Platform

**Business outcome:** Provide a trusted, explainable customer transaction view from multiple
source contracts and demonstrate how the same governed product can be planned, built, verified,
and promoted with Azure DevOps across Azure and AWS deployment planes.

**Epic success measures:**

- Two distinct mock sources produce the same canonical transaction contract.
- Categorization, deduplication, aggregation, authorization, and freshness are verified by tests.
- A clean checkout builds and runs with Docker using documented commands.
- CI creates one source-commit-bound, scanned release candidate with tests, coverage, SBOM, and
  vulnerability evidence.
- Azure Development is deployed and verified through workload identity and protected resources.
- AWS Development is deployed using temporary federated credentials and produces API-contract
  parity for the same approved synthetic fixture.
- UAT has named business scenarios, evidence, defects, and an explicit approval decision.
- PreProduction proves production-like configuration, monitoring, load, recovery, and rollback.
- Production promotion uses the approved immutable artifact and records approvers, work items,
  commits, migrations, verification, and operational handover.

**Epic definition of done:** All required Features are accepted; no unresolved Severity 1 or 2
defects remain; release, security, data-quality, and operational evidence is linked; and the
interview demonstration can be repeated from a clean checkout without production credentials.

## Work item hierarchy and ownership

Use the Azure DevOps Agile hierarchy:

```text
Epic
`-- Feature
    `-- User Story
        |-- Task
        `-- Bug
```

Recommended Area Paths:

| Area Path | Accountable capability |
|---|---|
| `TransactionHub/Product` | Business outcome, API behaviour, and UAT |
| `TransactionHub/Data` | Source contracts, quality, categorization, reconciliation |
| `TransactionHub/Platform/Azure` | Azure infrastructure, identity, deployment, operations |
| `TransactionHub/Platform/AWS` | AWS infrastructure, identity, deployment, operations |
| `TransactionHub/Security` | Threats, secrets, authorization, scanning, approvals |
| `TransactionHub/Operations` | Observability, resilience, recovery, support, handover |

Recommended tags use a controlled vocabulary: `Transaction-API`, `Data-Quality`, `Azure`, `AWS`,
`Docker`, `CI-CD`, `Security`, `UAT`, `PreProd`, `Production`, `Interview-Demo`, and `Blocked`.
Never place credentials, customer identifiers, or sensitive incident details in tags.

## Feature backlog

| ID | Feature | Outcome | Planning status |
|---|---|---|---|
| F01 | Delivery governance and repository controls | Work, decisions, code, and release evidence are traceable | Ready |
| F02 | Trusted transaction product | Sources become authorized, categorized, aggregated API results | Implemented; link evidence |
| F03 | Secure CI and software supply chain | Every change is tested, scanned, packaged, and reproducible | Implemented foundation; extend |
| F04 | Azure Development deployment plane | The release candidate runs and is observable in Azure Development | Ready |
| F05 | AWS Development deployment and parity | The same product contract runs through AWS-native controls | Planned |
| F06 | UAT and business acceptance | Business and data stakeholders accept named scenarios | Planned |
| F07 | PreProduction operational readiness | Production-like risks and recovery controls are evidenced | Planned |
| F08 | Production release, handover, and demonstration | Release and support ownership are controlled and explainable | Planned |

## Azure DevOps-ready User Stories

`Implemented; link evidence` means the code exists in this repository. Close the story only after
the real repository, test, pipeline, or document evidence is linked to the work item.

### F01 - Delivery governance and repository controls

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-101 | Define the Epic, Features, success measures, risks, and dependencies | 3 | Approved hierarchy and this baseline linked from the Epic |
| US-102 | Configure Area Paths, dated iterations, controlled tags, and team capacity | 3 | Board and iteration settings screenshot or review record |
| US-103 | Protect the default branch with PR, reviewer, work-item, comment, and build policies | 5 | A test PR proves direct/unsafe merge paths are blocked |
| US-104 | Create a release-readiness dashboard and Delivery Plan | 5 | Feature rollup, dependencies, blockers, quality, and deployment status visible |
| US-105 | Create protected Azure DevOps Environments and least-privilege resource permissions | 8 | Environment owners, pipeline permissions, approvals, and exclusive locks reviewed |

### F02 - Trusted transaction product

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-201 | Ingest two independently shaped mock transaction sources | 5 | JSON Lines and CSV contract tests; both source IDs present |
| US-202 | Normalize, validate, quarantine, and preserve source lineage | 8 | Positive and invalid fixtures produce canonical and rejected outcomes |
| US-203 | Categorize transactions deterministically and record rule outcomes | 5 | Category precedence, unmatched, and repeatability tests pass |
| US-204 | Deduplicate retries and reconcile detail with aggregates | 8 | Replay is idempotent and independent expected totals reconcile |
| US-205 | Expose secure transaction, detail, summary, and category APIs | 8 | OpenAPI, filters, pagination, authorization, freshness, and error tests pass |
| US-206 | Provide a runnable Docker and PostgreSQL demonstration | 5 | Clean build, migration, seed, readiness, API smoke, and teardown evidence |

### F03 - Secure CI and software supply chain

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-301 | Run lint, unit, contract, migration, and coverage gates on every PR | 5 | Published results; API branch coverage remains at least 85 percent |
| US-302 | Build and smoke-test the root Dockerfile with PostgreSQL | 5 | Image build, Alembic migration, readiness, and API smoke results are green |
| US-303 | Scan dependencies, source, image, secrets, and infrastructure | 5 | Blocking findings policy plus retained reports and reviewed exceptions |
| US-304 | Publish an immutable release candidate, digest, SBOM, and source metadata | 5 | Artifact checksum and source commit are recorded and verified |
| US-305 | Add UAT and PreProduction pipeline templates without rebuilding the artifact | 8 | One release candidate is promoted through each logical environment |
| US-306 | Add build, release, commit, cloud, and environment tags | 3 | Pipeline run and cloud resource tags use the controlled vocabulary |

### F04 - Azure Development deployment plane

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-401 | Configure Azure plan and apply identities with workload federation | 8 | No long-lived deployment secret; role scope and pipeline authorization reviewed |
| US-402 | Provision the Azure Development foundation from reviewed Terraform | 8 | Saved plan, approval, apply output, state separation, and resource tags retained |
| US-403 | Apply database migrations and deploy the immutable API image | 8 | Live image digest matches the approved release metadata |
| US-404 | Deploy and validate the Databricks development bundle without starting production schedules | 8 | Bundle validation/deployment succeeds; recurring job remains paused |
| US-405 | Prove readiness, authentication denial, telemetry, and an actionable alert | 5 | Synthetic checks and alert evidence link to a runbook |

### F05 - AWS Development deployment and parity

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-501 | Define the AWS Terraform module boundary and isolated state | 5 | Reviewed VPC, ECR, ECS/Fargate, RDS, Secrets Manager, and CloudWatch plan |
| US-502 | Federate Azure Pipelines to an AWS deployment role | 8 | Pipeline obtains temporary credentials; no stored AWS access keys exist |
| US-503 | Deploy the source-commit-bound API release to AWS Development | 8 | ECR digest, ECS task definition, migration, and readiness evidence retained |
| US-504 | Apply AWS-native monitoring, secret, IAM, network, budget, and resource tags | 8 | Least privilege, alarms, cost guardrails, and ownership tags reviewed |
| US-505 | Run cross-cloud API and fixture parity tests | 5 | Azure and AWS return contract-compatible results for the named fixture |

### F06 - UAT and business acceptance

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-601 | Define UAT personas, scenarios, expected outcomes, and signatories | 5 | Business, data, security, and support acceptance matrix approved |
| US-602 | Deploy the approved release candidate and synthetic UAT data | 5 | UAT uses no production data and records artifact/dataset versions |
| US-603 | Validate search, category, summary, authorization, and freshness journeys | 8 | Results and reconciliation are attached to the UAT test run |
| US-604 | Triage UAT defects and record the acceptance decision | 5 | No open acceptance-blocking defect; approver decision and exceptions linked |

### F07 - PreProduction operational readiness

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-701 | Deploy a production-like configuration with demo shortcuts disabled | 8 | Entra auth, external migrations, non-demo data, and production guardrails verified |
| US-702 | Establish measured API, data-freshness, and capacity baselines | 8 | Load profile, p95/p99, error rate, resource use, and bottlenecks recorded |
| US-703 | Complete security, access, network, vulnerability, and audit verification | 8 | Findings are resolved, risk accepted by an owner, or block promotion |
| US-704 | Rehearse backup, restore, replay, failure, and rollback | 8 | Timed exercise meets or revises the provisional RPO/RTO and rollback target |
| US-705 | Approve the Production readiness review | 5 | Operations, security, data, business, and release owners sign the checklist |

### F08 - Production release, handover, and demonstration

| ID | User Story title | Points | Acceptance evidence |
|---|---|---:|---|
| US-801 | Prepare the change, migration, release, communication, and rollback plan | 5 | Approved change record references the exact release candidate |
| US-802 | Promote the immutable artifact through the protected Production environment | 8 | Branch, approver, exclusive-lock, schedule, and separation-of-duties checks pass |
| US-803 | Execute controlled rollout and post-deployment verification | 8 | Health, authorization, digest, freshness, reconciliation, and alert checks pass |
| US-804 | Complete operational handover and close residual actions | 5 | Owners, SLOs, dashboards, alerts, runbooks, support, and review cadence accepted |
| US-805 | Produce and rehearse the interview demonstration pack | 5 | Clean-checkout demo, architecture narrative, screenshots, PDF, and fallback evidence work |

## Two-week Sprint plan

| Iteration | Dates | Sprint goal | Principal Stories | Exit criteria |
|---|---|---|---|---|
| Sprint 01 - Govern and validate | 2026-07-27 to 2026-08-07 | Make the repository and delivery process reviewable | US-101 to US-105; link US-201 to US-206 and US-301 to US-304 evidence | Protected PR path and validate-only pipeline are green; no exposed credential remains active |
| Sprint 02 - Azure Development | 2026-08-10 to 2026-08-21 | Deploy and observe the approved release in Azure Development | US-305, US-306, US-401 to US-405 | Azure Development smoke, auth, digest, telemetry, and cost tags pass |
| Sprint 03 - AWS Development parity | 2026-08-24 to 2026-09-04 | Prove secure independent deployment in AWS | US-501 to US-505 | AWS Development is healthy and cross-cloud contract parity passes |
| Sprint 04 - UAT acceptance | 2026-09-07 to 2026-09-18 | Obtain evidence-based business and data acceptance | US-601 to US-604 plus accepted defect fixes | UAT sign-off or explicit no-go decision is recorded |
| Sprint 05 - PreProduction readiness | 2026-09-21 to 2026-10-02 | Prove production-like security, capacity, monitoring, and recovery | US-701 to US-705 | Readiness review approves promotion or records blocking actions |
| Sprint 06 - Release and handover | 2026-10-05 to 2026-10-16 | Release safely and make the service and interview story repeatable | US-801 to US-805 | Production verification, handover, retrospective, and rehearsal pack are complete |

Feature and story priority can change during refinement, but Sprint goals and exit criteria must
remain outcome-based. Do not pull all cloud and data-platform work into the first Sprint merely
to make the board look busy.

## Environment and approval model

| Environment | Purpose | Trigger | Required gate and evidence |
|---|---|---|---|
| Development | Engineering integration | Automatic after protected merge and green release build | Terraform plan/apply controls, migration, smoke, security, tags, telemetry |
| UAT | Business and data acceptance | Promotion of the same Development release candidate | Product/data approver, UAT results, reconciliation, accepted defects |
| PreProduction | Production-like rehearsal | Explicit release-candidate selection | Security/operations/release approval, load, restore, rollback, monitoring |
| Production | Live controlled service | Approved change window | Business/release approval, branch control, exclusive lock, immutable digest, post-checks |

Create separate Azure DevOps Environment names for cloud and lifecycle where a deployment is
real, for example `txhub-azure-dev`, `txhub-azure-uat`, `txhub-azure-preprod`, and
`txhub-azure-prod`. Start AWS with `txhub-aws-dev` and `txhub-aws-uat`; do not create the
impression that AWS Production exists before it has an owner and operating model.

Approvals and checks belong on protected Environments, service connections, agent pools, and
other resources rather than being simulated by a YAML prompt. The requester should not approve
their own Production deployment. Only named pipelines receive permission to use deployment
identities.

## Board workflow and working agreements

Recommended board columns and WIP limits:

| Column | Exit policy | WIP limit |
|---|---|---:|
| New | Outcome and parent Feature identified | - |
| Ready | Definition of Ready satisfied and dependencies understood | 10 |
| Active | Owner assigned and implementation started | 5 |
| Code Review | PR, tests, security, and documentation ready for review | 3 |
| Validation | Acceptance evidence is being collected | 3 |
| Done | Acceptance criteria and Definition of Done satisfied | - |

**Definition of Ready:** named actor and value; testable acceptance criteria; parent Feature,
Area Path, Iteration, estimate, dependencies, risk, data classification, and target environment;
required access and synthetic test data are available.

**Definition of Done:** reviewed change; linked work item, commit, and PR; automated tests and
security gates pass; documentation and runbook updated; deployment/acceptance evidence linked;
no unresolved blocking defect; Product Owner or delegated accepter accepts the outcome.

Use `Blocked` only with a blocking reason, owner, next action, and review date. A story may not be
closed because code exists if the required acceptance or operational evidence is still missing.

## Delivery Plan, queries, and dashboard

Create one Delivery Plan named **Transaction Hub - Multi-Cloud Release Plan** showing Feature
rollup across the six dated iterations. Add milestone markers for Azure Development Ready, AWS
Parity Proven, UAT Sign-off, PreProduction Ready, and Production Go-live.

Recommended shared queries:

- Current Sprint - Active, Blocked, and Unassigned
- Stories Without Acceptance Criteria or Story Points
- Features Without Child Stories
- Pull Requests or Builds Without Linked Work Items
- UAT Defects by Severity and Decision
- PreProduction Readiness Blockers
- Production Candidate Evidence Gaps
- Work Implemented but Awaiting Evidence Link

Recommended dashboard widgets:

- Sprint burndown and cumulative flow
- Feature progress and Delivery Plan link
- Open defects by severity and age
- Latest CI, container scan, and test trend
- Code coverage trend
- Latest deployment per real Environment
- UAT and PreProduction readiness query tiles
- Operational risk and dependency query tiles

## Dependencies, risks, and immediate controls

| Risk or dependency | Control / next action |
|---|---|
| Azure DevOps authentication hygiene | Never commit or share PATs; revoke any credential shared outside its approved channel and prefer interactive or federated authentication |
| Current YAML models only Development and Production | Add reusable UAT and PreProduction templates, protected Environments, variable groups, and state separation |
| Azure cloud foundation has not been proven in the target account | Run validate-only first; confirm subscription, quota, network, DNS, identity, and budget before apply |
| AWS is documented but not implemented | Limit first AWS increment to the serving path and parity evidence; do not claim full data-platform parity |
| Full Azure plus AWS plus Databricks can create material cost | Apply budgets, expiry tags, minimum capacity, scheduled teardown, and an approved demo window |
| Private deployment paths need reachable agents | Prove DNS, routing, tools, identity, and least privilege before enabling protected applies |
| Interview day connectivity can fail | Use local Docker as the live proof and retain sanitized pipeline screenshots, reports, PDF, and API results |

## Immediate next backlog actions

1. Confirm authentication hygiene and revoke any credential shared outside its approved channel.
2. Publish the reviewed assessment changes on a feature branch and create a linked pull request.
3. Run the existing YAML pipeline with every deployment parameter off and make validation green.
4. Create the Epic and eight Features, then import and refine the User Stories above.
5. Configure dated Iterations, Area Paths, controlled tags, branch policies, and the Delivery Plan.
6. Configure UAT and PreProduction only after their independent state, identity, protected
   Environments, Databricks targets, private agents, and acceptance owners are ready.
7. Enable Azure Development deployment only after validation and the target account controls pass.
