data "azurerm_client_config" "current" {}

resource "azurerm_resource_group" "this" {
  name     = local.resource_group_name
  location = var.location
  tags     = local.common_tags
}

resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  sku                 = "PerGB2018"
  retention_in_days   = var.environment == "prod" ? 90 : 30
  tags                = local.common_tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"
  tags                = local.common_tags
}

resource "azurerm_virtual_network" "this" {
  name                = "vnet-${local.prefix}"
  address_space       = local.address_space
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.common_tags
}

resource "azurerm_network_security_group" "databricks" {
  name                = "nsg-databricks-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.common_tags
}

resource "azurerm_subnet" "databricks_public" {
  name                 = "snet-databricks-public"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.subnet_cidrs.databricks_public]
  service_endpoints    = ["Microsoft.Storage", "Microsoft.KeyVault"]

  delegation {
    name = "databricks"
    service_delegation {
      name    = "Microsoft.Databricks/workspaces"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action", "Microsoft.Network/virtualNetworks/subnets/prepareNetworkPolicies/action", "Microsoft.Network/virtualNetworks/subnets/unprepareNetworkPolicies/action"]
    }
  }
}

resource "azurerm_subnet" "databricks_private" {
  name                 = "snet-databricks-private"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.subnet_cidrs.databricks_private]
  service_endpoints    = ["Microsoft.Storage", "Microsoft.KeyVault"]

  delegation {
    name = "databricks"
    service_delegation {
      name    = "Microsoft.Databricks/workspaces"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action", "Microsoft.Network/virtualNetworks/subnets/prepareNetworkPolicies/action", "Microsoft.Network/virtualNetworks/subnets/unprepareNetworkPolicies/action"]
    }
  }
}

resource "azurerm_subnet_network_security_group_association" "databricks_public" {
  subnet_id                 = azurerm_subnet.databricks_public.id
  network_security_group_id = azurerm_network_security_group.databricks.id
}

resource "azurerm_subnet_network_security_group_association" "databricks_private" {
  subnet_id                 = azurerm_subnet.databricks_private.id
  network_security_group_id = azurerm_network_security_group.databricks.id
}

resource "azurerm_subnet" "container_apps" {
  name                 = "snet-container-apps"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.subnet_cidrs.container_apps]
  service_endpoints    = ["Microsoft.Storage", "Microsoft.KeyVault"]

  delegation {
    name = "container-apps"
    service_delegation {
      name = "Microsoft.App/environments"
    }
  }
}

resource "azurerm_subnet" "postgres" {
  name                 = "snet-postgres"
  resource_group_name  = azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [local.subnet_cidrs.postgres]

  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_private_dns_zone" "postgres" {
  name                = "${local.prefix}.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.common_tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "postgres" {
  name                  = "postgres-vnet-link"
  private_dns_zone_name = azurerm_private_dns_zone.postgres.name
  virtual_network_id    = azurerm_virtual_network.this.id
  resource_group_name   = azurerm_resource_group.this.name
  tags                  = local.common_tags
}

resource "azurerm_storage_account" "lakehouse" {
  name                            = local.storage_name
  resource_group_name             = azurerm_resource_group.this.name
  location                        = azurerm_resource_group.this.location
  account_tier                    = "Standard"
  account_replication_type        = var.environment == "prod" ? "ZRS" : "LRS"
  account_kind                    = "StorageV2"
  is_hns_enabled                  = true
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  local_user_enabled              = false
  tags                            = local.common_tags
}

resource "azurerm_storage_container" "landing" {
  name                  = "landing"
  storage_account_id    = azurerm_storage_account.lakehouse.id
  container_access_type = "private"
}

resource "azurerm_storage_container" "lakehouse" {
  name                  = "lakehouse"
  storage_account_id    = azurerm_storage_account.lakehouse.id
  container_access_type = "private"
}

resource "azurerm_storage_container" "checkpoints" {
  name                  = "checkpoints"
  storage_account_id    = azurerm_storage_account.lakehouse.id
  container_access_type = "private"
}

resource "azurerm_databricks_access_connector" "this" {
  name                = "ac-${local.prefix}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  tags                = local.common_tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "databricks_storage" {
  scope                = azurerm_storage_account.lakehouse.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.this.identity[0].principal_id
}

resource "azurerm_databricks_workspace" "this" {
  name                        = "dbw-${local.prefix}"
  resource_group_name         = azurerm_resource_group.this.name
  location                    = azurerm_resource_group.this.location
  sku                         = "premium"
  managed_resource_group_name = "rg-dbw-managed-${local.prefix}"
  tags                        = local.common_tags

  custom_parameters {
    no_public_ip                                         = true
    virtual_network_id                                   = azurerm_virtual_network.this.id
    public_subnet_name                                   = azurerm_subnet.databricks_public.name
    private_subnet_name                                  = azurerm_subnet.databricks_private.name
    public_subnet_network_security_group_association_id  = azurerm_subnet_network_security_group_association.databricks_public.id
    private_subnet_network_security_group_association_id = azurerm_subnet_network_security_group_association.databricks_private.id
  }
}

resource "azurerm_eventhub_namespace" "this" {
  name                          = "evhns-${local.prefix}"
  location                      = azurerm_resource_group.this.location
  resource_group_name           = azurerm_resource_group.this.name
  sku                           = "Standard"
  capacity                      = var.environment == "prod" ? 2 : 1
  auto_inflate_enabled          = var.environment == "prod"
  maximum_throughput_units      = var.environment == "prod" ? 4 : null
  local_authentication_enabled  = false
  minimum_tls_version           = "1.2"
  public_network_access_enabled = true
  tags                          = local.common_tags
}

resource "azurerm_eventhub" "transactions" {
  name              = "transaction-events"
  namespace_id      = azurerm_eventhub_namespace.this.id
  partition_count   = var.environment == "prod" ? 8 : 2
  message_retention = 7
}

resource "azurerm_eventhub_consumer_group" "databricks" {
  name                = "databricks-lakehouse"
  namespace_name      = azurerm_eventhub_namespace.this.name
  eventhub_name       = azurerm_eventhub.transactions.name
  resource_group_name = azurerm_resource_group.this.name
  user_metadata       = "Dedicated consumer group for the transaction lakehouse"
}

resource "azurerm_key_vault" "this" {
  name                          = "kv-${local.prefix}"
  location                      = azurerm_resource_group.this.location
  resource_group_name           = azurerm_resource_group.this.name
  tenant_id                     = data.azurerm_client_config.current.tenant_id
  sku_name                      = "standard"
  rbac_authorization_enabled    = true
  purge_protection_enabled      = var.environment == "prod"
  soft_delete_retention_days    = 30
  public_network_access_enabled = true
  tags                          = local.common_tags
}

resource "azurerm_role_assignment" "bootstrap_key_vault_admin" {
  scope                = azurerm_key_vault.this.id
  role_definition_name = "Key Vault Administrator"
  principal_id         = var.administrator_object_id
}

resource "azurerm_postgresql_flexible_server" "this" {
  name                         = "psql-${local.prefix}"
  resource_group_name          = azurerm_resource_group.this.name
  location                     = azurerm_resource_group.this.location
  version                      = "16"
  delegated_subnet_id          = azurerm_subnet.postgres.id
  private_dns_zone_id          = azurerm_private_dns_zone.postgres.id
  administrator_login          = var.postgres_admin_username
  administrator_password       = var.postgres_admin_password
  zone                         = "1"
  storage_mb                   = var.environment == "prod" ? 131072 : 32768
  sku_name                     = var.environment == "prod" ? "GP_Standard_D4s_v3" : "B_Standard_B1ms"
  backup_retention_days        = var.environment == "prod" ? 35 : 7
  geo_redundant_backup_enabled = var.environment == "prod"
  tags                         = local.common_tags

  dynamic "high_availability" {
    for_each = var.environment == "prod" ? [1] : []
    content {
      mode                      = "ZoneRedundant"
      standby_availability_zone = "2"
    }
  }

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
}

resource "azurerm_postgresql_flexible_server_database" "transactions" {
  name      = "transactions"
  server_id = azurerm_postgresql_flexible_server.this.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "random_password" "api_database" {
  length  = 40
  special = false
}

resource "random_password" "publisher_database" {
  length  = 40
  special = false
}

resource "azurerm_key_vault_secret" "migration_database_url" {
  name         = "migration-database-url"
  value        = "postgresql+psycopg://${var.postgres_admin_username}:${urlencode(var.postgres_admin_password)}@${azurerm_postgresql_flexible_server.this.fqdn}:5432/${azurerm_postgresql_flexible_server_database.transactions.name}?sslmode=verify-full"
  key_vault_id = azurerm_key_vault.this.id
  content_type = "Privileged migration-only SQLAlchemy PostgreSQL connection URL"

  depends_on = [azurerm_role_assignment.bootstrap_key_vault_admin]
}

resource "azurerm_key_vault_secret" "api_database_url" {
  name         = "query-api-database-url"
  value        = "postgresql+psycopg://txhub_api:${urlencode(random_password.api_database.result)}@${azurerm_postgresql_flexible_server.this.fqdn}:5432/${azurerm_postgresql_flexible_server_database.transactions.name}?sslmode=verify-full"
  key_vault_id = azurerm_key_vault.this.id
  content_type = "Least-privilege query API SQLAlchemy PostgreSQL connection URL"

  depends_on = [azurerm_role_assignment.bootstrap_key_vault_admin]
}

resource "azurerm_key_vault_secret" "api_database_password" {
  name         = "query-api-database-password"
  value        = random_password.api_database.result
  key_vault_id = azurerm_key_vault.this.id
  content_type = "Query API database role password"

  depends_on = [azurerm_role_assignment.bootstrap_key_vault_admin]
}

resource "azurerm_key_vault_secret" "publisher_database_password" {
  name         = "publisher-database-password"
  value        = random_password.publisher_database.result
  key_vault_id = azurerm_key_vault.this.id
  content_type = "Databricks projection publisher database role password"

  depends_on = [azurerm_role_assignment.bootstrap_key_vault_admin]
}

resource "azurerm_container_registry" "this" {
  name                          = substr(replace("acr${local.prefix}", "-", ""), 0, 50)
  resource_group_name           = azurerm_resource_group.this.name
  location                      = azurerm_resource_group.this.location
  sku                           = var.environment == "prod" ? "Premium" : "Basic"
  admin_enabled                 = false
  public_network_access_enabled = true
  tags                          = local.common_tags
}

resource "azurerm_user_assigned_identity" "api" {
  name                = "id-api-${local.prefix}"
  location            = azurerm_resource_group.this.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.common_tags
}

resource "azurerm_role_assignment" "api_acr_pull" {
  scope                = azurerm_container_registry.this.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.api.principal_id
}

resource "azurerm_role_assignment" "api_key_vault_secret" {
  scope                = "${azurerm_key_vault.this.id}/secrets/${azurerm_key_vault_secret.api_database_url.name}"
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.api.principal_id
}

resource "azurerm_container_app_environment" "this" {
  name                           = "cae-${local.prefix}"
  location                       = azurerm_resource_group.this.location
  resource_group_name            = azurerm_resource_group.this.name
  infrastructure_subnet_id       = azurerm_subnet.container_apps.id
  internal_load_balancer_enabled = true
  zone_redundancy_enabled        = var.environment == "prod"
  logs_destination               = "log-analytics"
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.this.id
  tags                           = local.common_tags
}

resource "azurerm_private_dns_zone" "container_apps" {
  name                = azurerm_container_app_environment.this.default_domain
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.common_tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "container_apps" {
  name                  = "container-apps-vnet-link"
  private_dns_zone_name = azurerm_private_dns_zone.container_apps.name
  resource_group_name   = azurerm_resource_group.this.name
  virtual_network_id    = azurerm_virtual_network.this.id
  registration_enabled  = false
  tags                  = local.common_tags
}

resource "azurerm_private_dns_a_record" "container_apps_wildcard" {
  name                = "*"
  zone_name           = azurerm_private_dns_zone.container_apps.name
  resource_group_name = azurerm_resource_group.this.name
  ttl                 = 60
  records             = [azurerm_container_app_environment.this.static_ip_address]
}

resource "azurerm_container_app" "api" {
  count                        = var.api_image == "" ? 0 : 1
  name                         = "ca-api-${local.prefix}"
  container_app_environment_id = azurerm_container_app_environment.this.id
  resource_group_name          = azurerm_resource_group.this.name
  revision_mode                = "Single"
  tags                         = local.common_tags

  depends_on = [
    azurerm_role_assignment.api_acr_pull,
    azurerm_role_assignment.api_key_vault_secret,
    azurerm_private_dns_a_record.container_apps_wildcard,
  ]

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.api.id]
  }

  registry {
    server   = azurerm_container_registry.this.login_server
    identity = azurerm_user_assigned_identity.api.id
  }

  secret {
    name                = "database-url"
    identity            = azurerm_user_assigned_identity.api.id
    key_vault_secret_id = azurerm_key_vault_secret.api_database_url.versionless_id
  }

  ingress {
    external_enabled = var.enable_vnet_ingress
    target_port      = 8080
    transport        = "http"

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  template {
    min_replicas = var.environment == "prod" ? 2 : 1
    max_replicas = var.environment == "prod" ? 10 : 2

    container {
      name   = "query-api"
      image  = var.api_image
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "QUERY_API_ENVIRONMENT"
        value = local.api_environment
      }

      env {
        name        = "QUERY_API_DATABASE_URL"
        secret_name = "database-url"
      }

      env {
        name  = "QUERY_API_AUTO_CREATE_SCHEMA"
        value = "false"
      }

      env {
        name  = "QUERY_API_AUTH_MODE"
        value = "entra"
      }

      env {
        name  = "QUERY_API_ENTRA_TENANT_ID"
        value = data.azurerm_client_config.current.tenant_id
      }

      env {
        name  = "QUERY_API_ENTRA_AUDIENCE"
        value = var.api_audience
      }

      env {
        name  = "QUERY_API_ENTRA_REQUIRED_SCOPE"
        value = var.api_required_scope
      }

      env {
        name  = "QUERY_API_ENTRA_UNRESTRICTED_ROLE"
        value = var.api_unrestricted_role
      }

      env {
        name  = "QUERY_API_ENTRA_CUSTOMER_IDS_CLAIM"
        value = var.api_customer_ids_claim
      }

      env {
        name  = "QUERY_API_FRESHNESS_THRESHOLD_SECONDS"
        value = tostring(var.api_freshness_threshold_seconds)
      }

      env {
        name  = "QUERY_API_ENABLE_HSTS"
        value = "true"
      }

      env {
        name  = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        value = azurerm_application_insights.this.connection_string
      }

      liveness_probe {
        transport = "HTTP"
        path      = "/health/live"
        port      = 8080
      }

      readiness_probe {
        transport = "HTTP"
        path      = "/health/ready"
        port      = 8080
      }
    }
  }
}
