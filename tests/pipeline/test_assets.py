from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import yaml

from transaction_hub_pipeline import TransactionCategory, normalize_transaction


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABRICKS_ROOT = PROJECT_ROOT / "databricks"


def test_repository_sample_data_matches_both_normalization_contracts() -> None:
    ingested_at = datetime(2026, 7, 20, 7, 0, tzinfo=timezone.utc)
    source_a_path = PROJECT_ROOT / "sample-data" / "source-a" / "transactions.jsonl"
    source_b_path = PROJECT_ROOT / "sample-data" / "source-b" / "transactions.csv"

    source_a = [
        normalize_transaction("source_a", json.loads(line), ingested_at=ingested_at)
        for line in source_a_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with source_b_path.open(encoding="utf-8", newline="") as file:
        source_b = [
            normalize_transaction("source_b", row, ingested_at=ingested_at)
            for row in csv.DictReader(file)
        ]

    assert source_a
    assert source_b
    categories = {item.category for item in source_a + source_b}
    assert {
        TransactionCategory.DINING,
        TransactionCategory.GROCERIES,
        TransactionCategory.TRANSPORT,
        TransactionCategory.UTILITIES,
    } <= categories


def test_generator_emits_both_source_contracts_and_quarantine_fixture(
    tmp_path: Path,
) -> None:
    script = DATABRICKS_ROOT / "tools" / "generate_mock_data.py"
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--output",
            str(tmp_path),
            "--count",
            "3",
            "--include-invalid",
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    source_a_lines = (
        (tmp_path / "source_a" / "transactions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    source_a = [json.loads(line) for line in source_a_lines]
    with (tmp_path / "source_b" / "transactions.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        source_b = list(csv.DictReader(file))

    assert len(source_a) == 4
    assert len(source_b) == 3
    assert source_a[0]["account_id"] == source_b[0]["account_ref"]
    assert source_b[0]["customer_id"] == source_a[0]["customer_id"]
    assert source_a[-1]["transaction_id"] == "A-INVALID"


def test_pipeline_uses_current_api_and_has_quality_layers() -> None:
    source = (DATABRICKS_ROOT / "src" / "pipeline.py").read_text(encoding="utf-8")

    assert "from pyspark import pipelines as dp" in source
    assert "import dlt" not in source
    for dataset_constant in (
        "BRONZE_SOURCE_A",
        "BRONZE_SOURCE_B",
        "SILVER_TRANSACTIONS",
        "SILVER_QUARANTINE",
        "GOLD_TRANSACTIONS",
        "GOLD_DAILY_SPEND",
    ):
        assert f"name={dataset_constant}" in source
    assert "@dp.expect_all_or_drop" in source


def test_bundle_wires_pipeline_refresh_and_governed_postgres_publish() -> None:
    bundle = (DATABRICKS_ROOT / "databricks.yml").read_text(encoding="utf-8")
    resources = (DATABRICKS_ROOT / "resources" / "lakehouse.resources.yml").read_text(
        encoding="utf-8"
    )
    job = (DATABRICKS_ROOT / "resources" / "refresh_and_publish.job.yml").read_text(
        encoding="utf-8"
    )
    publisher = (DATABRICKS_ROOT / "src" / "publish_to_postgres.py").read_text(
        encoding="utf-8"
    )
    connection = (
        DATABRICKS_ROOT / "sql" / "create_jdbc_connection.sql.tmpl"
    ).read_text(encoding="utf-8")
    serving_sql = (DATABRICKS_ROOT / "sql" / "postgres_serving_schema.sql").read_text(
        encoding="utf-8"
    )

    assert "resources/*.yml" in bundle
    assert "runtime_service_principal_name" in bundle
    assert "service_principal_name: ${var.runtime_service_principal_name}" in bundle
    assert "txhub_dev_postgres_jdbc" in bundle
    assert "txhub_prod_postgres_jdbc" in bundle
    assert "serverless: true" in resources
    assert "pipeline_id: ${resources.pipelines.transaction_lakehouse.id}" in job
    assert "pause_status: PAUSED" in job
    assert "databricks.connection" in publisher
    assert "projection_status_ingest" in publisher
    assert 'F.lower(F.col("direction")).alias("direction")' in publisher
    assert "secret('{{ secret_scope }}'" in connection
    assert "password '" not in connection
    assert "FROM public.transactions" in serving_sql
    assert "ON CONFLICT (source, source_transaction_id)" in serving_sql
    assert "SECURITY DEFINER" in serving_sql
    assert "SET search_path = pg_catalog, public, serving" in serving_sql
    assert "serving.projection_status_ingest" in serving_sql


def test_azure_delivery_assets_keep_remote_state_private_ingress_and_gates() -> None:
    terraform_root = PROJECT_ROOT / "infrastructure" / "terraform" / "azure"
    versions = (terraform_root / "versions.tf").read_text(encoding="utf-8")
    outputs = (terraform_root / "outputs.tf").read_text(encoding="utf-8")
    infrastructure = (terraform_root / "main.tf").read_text(encoding="utf-8")
    pipeline = (PROJECT_ROOT / "azure-pipelines.yml").read_text(encoding="utf-8")
    template = (
        PROJECT_ROOT / ".azuredevops" / "templates" / "stages" / "deploy-environment.yml"
    ).read_text(encoding="utf-8")

    assert 'backend "azurerm" {}' in versions
    assert '"https://${azurerm_databricks_workspace.this.workspace_url}"' in outputs
    assert 'output "container_app_id"' in outputs
    assert "internal_load_balancer_enabled = true" in infrastructure
    assert (
        'resource "azurerm_private_dns_a_record" "container_apps_wildcard"'
        in infrastructure
    )
    assert "azurerm_container_app_environment.this.static_ip_address" in infrastructure
    assert "lockBehavior: sequential" in pipeline
    assert "txhub-dev-private-agents" in pipeline
    assert "txhub-prod-private-agents" in pipeline
    assert (
        "${{ if or(parameters.deployDevelopment, parameters.deployProduction) }}"
        in pipeline
    )
    assert "${{ if parameters.deployProduction }}" in pipeline
    assert pipeline.count("enabled: true") == 2
    assert "eq(variables['Build.SourceBranch'], 'refs/heads/main')" in template
    assert template.count("- download: none") >= 3
    assert "environment: ${{ parameters.protectedEnvironment }}-release" in template
    assert "deployment: Release" in template
    assert "deployment: Deploy" not in template


def test_ci_smoke_reuses_build_once_image_and_blocks_high_findings() -> None:
    compose_path = PROJECT_ROOT / "compose.yaml"
    compose = compose_path.read_text(encoding="utf-8")
    compose_config = yaml.safe_load(compose)
    pipeline = (PROJECT_ROOT / "azure-pipelines.yml").read_text(encoding="utf-8")

    image_reference = (
        "image: ${TXHUB_API_IMAGE:-enterprise-transaction-query-api:local}"
    )
    assert compose.count(image_reference) == 2
    assert "127.0.0.1:8080:8080" in compose
    query_networks = compose_config["services"]["query-api"]["networks"]
    assert query_networks["frontend"]["gw_priority"] == 1
    assert "backend" in query_networks
    assert compose_config["services"]["postgres"]["networks"] == ["backend"]
    assert compose_config["services"]["migrate"]["networks"] == ["backend"]
    assert compose_config["networks"]["backend"]["internal"] is True
    assert compose_config["networks"]["frontend"]["driver"] == "bridge"
    assert "postgres:16.14-bookworm@sha256:" in compose
    assert "docker compose up --no-build --detach" in pipeline
    assert "Smoke test exact lightweight demo mode" in pipeline
    assert "QUERY_API_SEED_DEMO_DATA=true" in pipeline
    assert "bash scripts/install_terraform.sh" in pipeline
    assert "bash scripts/install_trivy.sh" in pipeline
    assert pipeline.count("TXHUB_API_IMAGE: $(apiImageLocal)") == 2
    assert pipeline.count("TXHUB_POSTGRES_IMAGE: $(postgresImage)") == 2
    image_gate = (
        "trivy image --exit-code 1 --severity HIGH,CRITICAL \\\n"
        "                --ignore-unfixed"
    )
    assert image_gate in pipeline
    assert pipeline.index("vulnerabilities.json") < pipeline.index(image_gate)
    assert "--scanners vuln,secret,misconfig" in pipeline
    assert "Compile demo infrastructure for security scan" in pipeline
    assert "trivy config --exit-code 1 --severity HIGH,CRITICAL" in pipeline
    assert pipeline.count('--file-patterns "pip:.*requirements') == 3
    assert '--file-patterns "pip:.*requirements-build\\\\.lock"' in pipeline
    assert "sha256sum query-api.tar.gz > query-api.tar.gz.sha256" in pipeline
    assert "--soft-fail-on" not in pipeline
    assert "--soft-fail" in pipeline
    assert "dependsOn:\n          - Api\n          - Lakehouse\n          - Infrastructure" in pipeline


def test_release_migrates_before_traffic_shift_and_verifies_live_image() -> None:
    template = (
        PROJECT_ROOT / ".azuredevops" / "templates" / "stages" / "deploy-environment.yml"
    ).read_text(encoding="utf-8")
    release = template[template.index("displayName: Apply release, migrate") :]

    assert "--require-hashes" in release
    assert 'requirements.lock"' in release
    assert "python\" -m alembic current" in release
    assert release.index("-m alembic upgrade head") < release.index(
        'terraform apply -input=false -lock-timeout=5m "${plan_dir}/tfplan"'
    )
    assert "*@sha256:*" in release
    assert "actual_image=" in release
    assert 'test "${actual_image}" = "${expected_image}"' in release
    assert 'test "${unauthorized_status}" = "401"' in release


def test_interview_demo_is_disposable_synthetic_and_cost_bounded() -> None:
    demo_root = PROJECT_ROOT / "infrastructure" / "bicep" / "demo"
    foundation = (demo_root / "foundation.bicep").read_text(encoding="utf-8")
    app = (demo_root / "app.bicep").read_text(encoding="utf-8")
    pipeline = (PROJECT_ROOT / "azure-pipelines.yml").read_text(encoding="utf-8")
    template = (
        PROJECT_ROOT / ".azuredevops" / "templates" / "stages" / "deploy-demo.yml"
    ).read_text(encoding="utf-8")

    assert "- name: deployDemo" in pipeline
    assert "default: false" in pipeline[pipeline.index("- name: deployDemo") :]
    assert "${{ if parameters.deployDemo }}" in pipeline
    assert "serviceConnection: txhub-demo" in pipeline
    assert "resourceGroupName: rg-txhub-demo" in pipeline
    assert "- name: demoLocation" in pipeline
    demo_location = pipeline[pipeline.index("- name: demoLocation") :]
    assert "default: southafricanorth" in demo_location
    assert "location: ${{ parameters.demoLocation }}" in pipeline
    assert "location: westeurope" not in pipeline
    assert "Validate lightweight demo infrastructure" in pipeline
    assert pipeline.count("az bicep build") >= 2

    assert "sku: {\n    name: 'Basic'" in foundation
    assert "dailyQuotaGb: json('0.1')" in foundation
    assert "purpose: 'interview-demo'" in foundation
    assert "'data-classification': 'synthetic'" in foundation
    assert "adminUserEnabled: false" in foundation
    assert "7f951dda-4ed3-4680-a7ca-43fe172d538d" in foundation

    assert "external: true" in app
    assert "minReplicas: 0" in app
    assert "maxReplicas: 1" in app
    assert "cpu: json('0.25')" in app
    assert "memory: '0.5Gi'" in app
    assert "QUERY_API_DATABASE_URL" in app
    assert "sqlite:////app/data/query-api.db" in app
    assert "QUERY_API_SEED_DEMO_DATA" in app
    assert "QUERY_API_AUTH_MODE" in app
    assert "value: 'development'" in app

    demo_assets = (foundation + app + template).lower()
    for excluded_service in (
        "microsoft.databricks",
        "microsoft.dbforpostgresql",
        "microsoft.eventhub",
        "microsoft.network/virtualnetworks",
    ):
        assert excluded_service not in demo_assets

    assert "ne(variables['Build.Reason'], 'PullRequest')" in template
    assert "eq(variables['Build.SourceBranch'], 'refs/heads/main')" in template
    assert "environment: ${{ parameters.protectedEnvironment }}" in template
    assert "deployment: DemoRelease" in template
    assert "deployment: Deploy" not in template
    assert "query-api@${digest}" in template
    assert "source_a,source_b" in template
    assert "verified-demo-evidence" in template
