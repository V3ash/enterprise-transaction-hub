resource "databricks_storage_credential" "lakehouse" {
  provider = databricks.workspace
  name     = "${local.catalog_name}_storage_credential"
  comment  = "Managed identity credential for the transaction lakehouse"

  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.this.id
  }

  depends_on = [azurerm_role_assignment.databricks_storage]
}

resource "databricks_external_location" "lakehouse" {
  provider        = databricks.workspace
  name            = "${local.catalog_name}_external_location"
  url             = "abfss://${azurerm_storage_container.lakehouse.name}@${azurerm_storage_account.lakehouse.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lakehouse.id
  comment         = "Governed transaction lakehouse storage"
}

resource "databricks_catalog" "this" {
  provider       = databricks.workspace
  name           = local.catalog_name
  comment        = "Transaction aggregation data product (${var.environment})"
  storage_root   = "${databricks_external_location.lakehouse.url}catalog"
  isolation_mode = "ISOLATED"
  properties = {
    environment = var.environment
    data_domain = "transactions"
  }
}

resource "databricks_schema" "schemas" {
  for_each     = toset(["bronze", "silver", "gold", "quarantine"])
  provider     = databricks.workspace
  catalog_name = databricks_catalog.this.name
  name         = each.value
  comment      = "${title(each.value)} layer for the transaction data product"
}

resource "databricks_volume" "landing" {
  for_each = {
    source_a_landing = "Landing zone for immutable source-A JSON Lines files"
    source_b_landing = "Landing zone for immutable source-B CSV files"
    jdbc_drivers     = "Approved JDBC driver artifacts for governed connections"
  }
  provider     = databricks.workspace
  catalog_name = databricks_catalog.this.name
  schema_name  = databricks_schema.schemas["bronze"].name
  name         = each.key
  volume_type  = "MANAGED"
  comment      = each.value
}

resource "databricks_grants" "catalog" {
  provider = databricks.workspace
  catalog  = databricks_catalog.this.name

  grant {
    principal  = var.data_engineers_principal
    privileges = ["USE_CATALOG"]
  }

  grant {
    principal  = var.api_readers_principal
    privileges = ["USE_CATALOG"]
  }

  grant {
    principal  = var.databricks_runtime_principal
    privileges = ["USE_CATALOG"]
  }
}

resource "databricks_grants" "engineering_schemas" {
  for_each = {
    for key, schema in databricks_schema.schemas : key => schema
    if key != "gold"
  }
  provider = databricks.workspace
  schema   = each.value.id

  grant {
    principal  = var.data_engineers_principal
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE", "CREATE_FUNCTION"]
  }

  grant {
    principal  = var.databricks_runtime_principal
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE", "CREATE_FUNCTION"]
  }
}

resource "databricks_grants" "gold" {
  provider = databricks.workspace
  schema   = databricks_schema.schemas["gold"].id

  grant {
    principal  = var.data_engineers_principal
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE", "CREATE_FUNCTION"]
  }

  grant {
    principal  = var.api_readers_principal
    privileges = ["USE_SCHEMA", "SELECT"]
  }

  grant {
    principal  = var.databricks_runtime_principal
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE", "CREATE_FUNCTION"]
  }
}

resource "databricks_grants" "landing_volumes" {
  for_each = databricks_volume.landing
  provider = databricks.workspace
  volume   = each.value.id

  grant {
    principal  = var.data_engineers_principal
    privileges = ["READ_VOLUME", "WRITE_VOLUME"]
  }

  grant {
    principal  = var.databricks_runtime_principal
    privileges = ["READ_VOLUME"]
  }
}
