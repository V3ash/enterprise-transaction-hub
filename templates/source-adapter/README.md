# Database source-adapter application template

This is a copyable application core for onboarding a database into the Enterprise
Transaction Hub. It does not activate a source or deploy cloud resources. The reviewed
manifest is disabled by default, contains references rather than credentials, and gives
business, database, data, and DevOps owners one contract to approve.

## What the template proves

- A finite extraction window is captured before paging begins.
- Rows are ordered by a composite `(updated_at, transaction_id)` keyset cursor; `OFFSET`
  pagination and unbounded full-table scans are avoided. Every composite cursor must be unique;
  the reader fails rather than silently skipping a duplicate split across page boundaries.
- Only a reviewed object and allowlisted columns are queried with parameterized values.
- Accepted and rejected rows are both published to deterministic immutable JSON Lines batches.
- The raw approved row, canonical payload, source versions, cursor range, counts, and SHA-256
  evidence are retained.
- Event IDs include the source transaction identity, source schema version, and raw-content hash,
  so a byte-identical retry keeps its ID while a source correction becomes a new observation.
- The checkpoint advances only after the batch is durably published. A retry accepts the same
  content and rejects a changed batch at the same cursor range.
- Activation and structural limits fail closed; volume and rejection thresholds produce explicit
  non-success outcomes. The freshness SLO is retained for production monitoring but is not
  enforced by this local runner.

The envelope's `source_changed_at` is the deterministic database cursor timestamp. It is not the
time at which the platform received the row. The production landing or Lakeflow ingestion boundary
must add its own trusted `ingested_at` timestamp so source latency and platform latency remain
separate and observable. Rejected records use the same `source_changed_at` cursor semantics.

The bundled filesystem sink and checkpoint are for local tests and bounded canaries. A bank
deployment must replace them with ADLS conditional-create publishing and a durable leased/ETag
checkpoint store. The production sink must also atomically claim one immutable batch range per
`(source, schema version, start cursor)`; the local directory scan is a single-runner safety check,
not a distributed lock. Native CDC/LSN extraction should replace timestamp polling whenever the
source provides a reliable commit position.

## Run the local canary

From the repository root on PowerShell:

```powershell
python templates/source-adapter/examples/create_sample_database.py work/source-canary/source.db
$env:PYTHONPATH = "templates/source-adapter/src"
$env:TXHUB_SOURCE_DATABASE_PATH = "work/source-canary/source.db"
$env:TXHUB_SOURCE_LANDING_PATH = "work/source-canary/landing"
$env:TXHUB_SOURCE_CHECKPOINT_PATH = "work/source-canary/checkpoints/sample.json"
python -m transaction_source_adapter validate `
  --manifest templates/source-adapter/source-manifest.example.json
python -m transaction_source_adapter run-once `
  --manifest templates/source-adapter/source-manifest.example.json `
  --allow-disabled
```

The example includes two valid records and one invalid record. Because its rejection threshold is
`0.5%`, the canary publishes all three records and exits with status `2` to prove that a quality
breach is visible without losing or silently skipping the rejected input.

## Create a real source adapter

1. Copy this directory to `services/source-adapter-<source-id>`.
2. Replace every sample owner, change reference, runbook reference, source identifier, approved
   view, field mapping, limit, and service-level value.
3. Prefer a source-owned read-only integration view. Confirm its stable transaction key,
   monotonic CDC/watermark, globally unique composite cursor, corrections, deletes, timezone,
   indexes, query cost, and control totals.
4. Add the approved database driver and cloud SDK to a source-specific `pyproject.toml`; generate
   hash-locked runtime and development requirements. Never add a DSN or credential to the
   manifest, source, image, logs, or pipeline variables.
5. Replace `DbApiKeysetReader` for a database dialect not using `LIMIT`, or for native CDC.
6. Replace `FileBatchSink` and `FileCheckpointStore` with production implementations that use
   private ADLS and lease/ETag compare-and-set semantics.
7. Add a non-root container, pinned base digest, SBOM, vulnerability/SAST/license/secret scans,
   unit and disposable-database integration tests, and a dedicated Azure Pipeline job.
8. Add a per-source/per-environment workload identity using the mechanism supported by its runtime
   and target: Azure managed identity or Entra workload federation for eligible Azure workloads,
   an HCS IAM agency with temporary credentials where the installed HCS service supports it, or a
   vault-delivered rotated certificate/secret or database-native service identity. Also add private
   DNS/routing, least-privilege source `SELECT`, landing/checkpoint permissions, monitoring, alerts,
   suspension, replay, and recovery.
9. Extend Lakeflow to consume this envelope. The repository's current runnable Lakeflow path still
   reads only the two mock file contracts; Event Hubs and real-source ingestion remain target-state
   seams until that work is implemented and canary-tested.
10. Keep `activation.enabled` false until the protected development canary reconciles valid,
    duplicate, invalid, count, and amount outcomes and every named owner approves activation.

## VM identity and Huawei Cloud Stack registration

Register every runtime in the bank's asset/CMDB, ownership, vulnerability, SIEM, recovery,
network, certificate, and privileged-access processes, applying the controls appropriate to that
runtime type. An HCS ECS or HCS-native container runtime belongs in the approved ManageOne
tenant/VDC, region, resource space/set, service catalog, quota, HCS IAM, VPC/security group, image,
and monitoring scopes. An Azure Container Apps job belongs in the approved Azure subscription and
resource group with Azure identity, network, policy, and monitoring controls; it is not registered
in ManageOne. Only the approved private inter-cloud connection and shared service ownership cross
those platform boundaries. Neither form of platform registration means Active Directory domain
join.

Domain join is justified only when a named dependency requires Group Policy, Kerberos/NTLM,
Windows Integrated Authentication, a domain service account, or a bank policy exception cannot be
obtained. ManageOne organization authorization, HCS IAM/API access, guest operating-system
administration, Azure DevOps agent enrollment, pipeline job service connections, and application
workload identity are separate controls. For a private Linux build agent or adapter runner, prefer
a dedicated non-interactive workload identity and controlled bastion/PAM administration. An HCS
ECS does not automatically receive Azure managed identity; use a bank-approved Entra federation or
certificate-based service principal, or Azure Arc identity only where Arc is explicitly onboarded.
The bank's Huawei Cloud Stack build standard remains authoritative.
