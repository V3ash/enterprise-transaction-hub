# Transaction Hub lakehouse

This module implements the Databricks data plane for the Enterprise Transaction
Hub. It ingests two deliberately different mock contracts, preserves immutable
source records, produces a governed canonical transaction model, quarantines
bad data, deduplicates cross-source events, and publishes API read models to
Azure Database for PostgreSQL.

## Data flow

| Layer | Dataset | Purpose |
|---|---|---|
| Bronze | `bronze_source_a` | Incremental JSON-Line ingestion with file lineage |
| Bronze | `bronze_source_b` | Incremental CSV ingestion with rescued schema data |
| Silver | `silver_transactions` | Validated canonical records and category rule lineage |
| Silver | `silver_transactions_quarantine` | Rejected records with field-level reasons and raw payloads |
| Gold | `gold_transactions` | Deterministic cross-source transaction survivors |
| Gold | `gold_transaction_duplicates` | Duplicate-to-survivor audit trail |
| Gold | `gold_customer_daily_spend` | API/analytics spend projection by category |
| Gold | `gold_account_daily_net_flow` | Account debit, credit, and net movement |

The pipeline uses the current `pyspark.pipelines` API. Auto Loader checkpoints,
pipeline state, expectation metrics, and Delta transactionality are managed by
Lakeflow Spark Declarative Pipelines. The pure code under
`src/transaction_hub_pipeline` deliberately imports neither Spark nor
Databricks, so source contracts and business rules run in a normal unit-test
process.

## Local test and fixture workflow

From the repository root:

```bash
python -m pip install --require-hashes \
  --requirement databricks/requirements-dev.lock
python -m pytest tests/pipeline -q
python databricks/tools/generate_mock_data.py \
  --output ./work/landing --count 25 --include-invalid
```

Upload the generated `source_a` and `source_b` files to the corresponding Unity
Catalog managed Volumes. Source A is one JSON object per line. Source B is CSV
with a header. Files are immutable; corrections arrive as new source events.

## Deploy with Declarative Automation Bundles

Prerequisites:

1. An Azure Databricks workspace attached to Unity Catalog and the Terraform-
   managed environment catalog (`txhub_dev` or `txhub_prod`) with `bronze`,
   `silver`, `gold`, and `quarantine` schemas.
2. Terraform-provisioned landing/driver Volumes and permission for the deployment
   service principal to create pipelines and jobs in the workspace.
3. An existing runtime service-principal application ID. Terraform grants its
   medallion/Volume access, the bundle configures it through `run_as`, and the
   environment-specific PostgreSQL connection grants `USE CONNECTION` manually.
4. Azure Database for PostgreSQL private connectivity from Databricks compute.

Validate and deploy:

```bash
cd databricks
databricks bundle validate -t dev \
  --var="runtime_service_principal_name=<application-id>"
databricks bundle deploy -t dev \
  --var="runtime_service_principal_name=<application-id>"
databricks bundle run -t dev refresh_and_publish \
  --var="runtime_service_principal_name=<application-id>"
```

The 02:15 `Africa/Johannesburg` schedule is deliberately deployed paused in every
environment. Unpause production only after the JDBC connection, database grants,
private connectivity, alerts, and a canary run have been verified. Override
`catalog`, landing paths, PostgreSQL connection, or the Azure publisher VM SKU
with bundle variables for another environment.

## PostgreSQL serving projection

1. Apply the query API Alembic migration, then apply
   `sql/postgres_serving_schema.sql` using a migration identity. It targets the
   migration-owned `public.transactions` table and creates a daily aggregate plus
   narrow `serving` ingest views with idempotent triggers.
2. Upload an approved PostgreSQL JDBC JAR to the `jdbc_drivers` managed Volume.
3. Render and execute `sql/create_jdbc_connection.sql.tmpl` as a metastore
   administrator. The template resolves credentials with Databricks `secret()`;
   no credential is stored in source or job parameters. Use the target-specific
   name `txhub_dev_postgres_jdbc` or `txhub_prod_postgres_jdbc`.
4. Grant the runtime service principal `USE CONNECTION` and database rights only
   on the three detail, aggregate, and status ingest views. Render
   `sql/postgres_publisher_grants.sql.tmpl` for
   the connection's database role; trigger functions run as the migration owner
   with a fixed `search_path`, so the publisher receives no base-table mutation
   privilege.

The publishing job uses the governed Unity Catalog JDBC connection and batched
Spark writes. PostgreSQL triggers apply `ON CONFLICT (source,
source_transaction_id) DO UPDATE`, so retries do not create duplicate API rows.
The connection-based write path requires Databricks Runtime 18.1 or later while
the JDBC Unity Catalog connection feature is in preview.

## Azure DevOps and identity

The repository-root `azure-pipelines.yml` runs tests, validates infrastructure,
builds the image once, and deploys the bundle behind protected Azure DevOps
Environment approvals. Azure Resource Manager service connections use workload
identity federation; the deployment task reuses the short-lived Azure CLI identity
for Databricks. There is no long-lived Databricks token or client secret.

The deployment service principal and runtime service principal are configured as
different identities. Deployment owns resource lifecycle; bundle `run_as` and
Terraform grants limit runtime to required data-plane privileges. Azure Key
Vault-backed secret scopes or direct
Databricks secret scopes hold the PostgreSQL credentials until workload-identity
authentication to the database is enabled.

## Operational behavior

- Expectations report quality metrics in the Lakeflow event log. Invalid rows
  remain queryable in quarantine with raw payload and source-file lineage.
- Canonical IDs are deterministic UUIDv8 values derived from source and source
  transaction ID. PostgreSQL additionally enforces the source composite key.
- Category decisions include rule ID and version for auditability.
- Gold tables use liquid clustering on common customer/account access paths.
- Pipeline refresh and serving publication are separate job tasks. PostgreSQL is
  never updated if the Lakeflow refresh fails.
- The current publisher performs full idempotent upserts and writes the governed
  projection watermark only after both data writes succeed, so a failed write does
  not appear fresh. The writes are not one database transaction and do not
  propagate Delta CDF tombstones, so partial failures, deletes, and
  reclassifications require controlled reconciliation/rebuild before recurrence.
- The job permits one active run; Azure DevOps deployments use an environment
  gate. Production alerts should target pipeline expectation failures, job
  failures, quarantine-rate thresholds, and projection latency.
