# Lightweight Azure interview demo

This Bicep root deploys a disposable public API slice for an interview. It intentionally does
not deploy Databricks, PostgreSQL, Event Hubs, ADLS, a VNet, or private agents. The full
enterprise design remains in `infrastructure/terraform/azure`.

The demo consists of a Basic Azure Container Registry, a Consumption Container Apps
environment, Log Analytics with a small daily cap, a managed image-pull identity, and one
Container App. The API scales from zero to at most one replica and recreates ten repeatable,
synthetic transactions in ephemeral SQLite storage after a cold start.

Deploy through `azure-pipelines.yml` with `deployDemo=true` and `demoLocation` set to a region
that passed Azure deployment validation for the target subscription. The checked-in portfolio
default is `southafricanorth`. The pipeline builds and scans the same image once, pushes it by
immutable digest, applies these templates, and verifies the live health, Swagger, transaction,
and source-summary endpoints.

This endpoint uses development authentication and must contain synthetic data only. Treat it
as a short-lived portfolio environment, not as production. Delete its dedicated resource group
after the interview:

```bash
az group delete --name rg-txhub-demo --yes --no-wait
```
