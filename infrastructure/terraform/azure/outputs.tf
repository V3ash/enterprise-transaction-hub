output "resource_group_name" {
  value = azurerm_resource_group.this.name
}

output "databricks_workspace_url" {
  value = "https://${azurerm_databricks_workspace.this.workspace_url}"
}

output "databricks_catalog" {
  value = databricks_catalog.this.name
}

output "storage_account_name" {
  value = azurerm_storage_account.lakehouse.name
}

output "event_hub_namespace" {
  value = azurerm_eventhub_namespace.this.name
}

output "event_hub_name" {
  value = azurerm_eventhub.transactions.name
}

output "container_registry" {
  value = azurerm_container_registry.this.login_server
}

output "postgres_fqdn" {
  value     = azurerm_postgresql_flexible_server.this.fqdn
  sensitive = true
}

output "api_fqdn" {
  value = var.api_image == "" ? null : azurerm_container_app.api[0].latest_revision_fqdn
}

output "container_app_id" {
  value = var.api_image == "" ? null : azurerm_container_app.api[0].id
}

output "deployed_api_image" {
  value = var.api_image
}

output "key_vault_name" {
  value = azurerm_key_vault.this.name
}
