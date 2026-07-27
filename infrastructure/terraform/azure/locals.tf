locals {
  default_networks = {
    dev = {
      address_space = ["10.42.0.0/20"]
      subnet_cidrs = {
        databricks_public  = "10.42.0.0/24"
        databricks_private = "10.42.1.0/24"
        container_apps     = "10.42.2.0/23"
        postgres           = "10.42.4.0/24"
      }
    }
    test = {
      address_space = ["10.47.0.0/20"]
      subnet_cidrs = {
        databricks_public  = "10.47.0.0/24"
        databricks_private = "10.47.1.0/24"
        container_apps     = "10.47.2.0/23"
        postgres           = "10.47.4.0/24"
      }
    }
    prod = {
      address_space = ["10.52.0.0/20"]
      subnet_cidrs = {
        databricks_public  = "10.52.0.0/24"
        databricks_private = "10.52.1.0/24"
        container_apps     = "10.52.2.0/23"
        postgres           = "10.52.4.0/24"
      }
    }
  }
  selected_network    = local.default_networks[var.environment]
  address_space       = var.address_space != null ? var.address_space : local.selected_network.address_space
  subnet_cidrs        = var.subnet_cidrs != null ? var.subnet_cidrs : local.selected_network.subnet_cidrs
  suffix              = random_string.suffix.result
  resource_group_name = coalesce(var.resource_group_name, "rg-${var.project_name}-${var.environment}-${var.location}")
  prefix              = "${var.project_name}-${var.environment}-${local.suffix}"
  storage_name        = substr(replace("st${var.project_name}${var.environment}${local.suffix}", "-", ""), 0, 24)
  catalog_name        = replace("${var.project_name}_${var.environment}", "-", "_")
  api_environment = {
    dev  = "development"
    test = "test"
    prod = "production"
  }[var.environment]

  common_tags = merge({
    application = "enterprise-transaction-hub"
    environment = var.environment
    managed-by  = "terraform"
    data-class  = "confidential"
    owner       = "data-platform"
  }, var.tags)
}

resource "random_string" "suffix" {
  length  = 6
  upper   = false
  special = false
}
