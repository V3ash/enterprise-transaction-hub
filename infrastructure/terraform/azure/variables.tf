variable "subscription_id" {
  description = "Azure subscription that owns the deployment."
  type        = string
}

variable "location" {
  description = "Azure region for regional resources."
  type        = string
  default     = "southafricanorth"
}

variable "environment" {
  description = "Short environment name used in resource names and tags."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "environment must be dev, test, or prod."
  }
}

variable "project_name" {
  description = "Short project identifier."
  type        = string
  default     = "txhub"
}

variable "resource_group_name" {
  description = "Optional resource-group override."
  type        = string
  default     = null
}

variable "address_space" {
  description = "Optional address-space override. Defaults are non-overlapping per environment."
  type        = list(string)
  default     = null
}

variable "subnet_cidrs" {
  description = "Optional subnet-CIDR override matching the VNet address space."
  type = object({
    databricks_public  = string
    databricks_private = string
    container_apps     = string
    postgres           = string
  })
  default = null
}

variable "administrator_object_id" {
  description = "Entra object ID granted Key Vault administration for bootstrap."
  type        = string
}

variable "data_engineers_principal" {
  description = "Existing Databricks account group granted data-engineering privileges."
  type        = string
  default     = "data-engineers"
}

variable "api_readers_principal" {
  description = "Existing Databricks account group/service principal granted Gold read access."
  type        = string
  default     = "transaction-api-readers"
}

variable "databricks_runtime_principal" {
  description = "Existing Databricks account service-principal application ID used as the Lakeflow job run identity."
  type        = string

  validation {
    condition     = length(trimspace(var.databricks_runtime_principal)) > 0
    error_message = "databricks_runtime_principal must be supplied."
  }
}

variable "postgres_admin_username" {
  description = "Bootstrap PostgreSQL administrator. Prefer Entra-only application access after deployment."
  type        = string
  default     = "txhubadmin"
}

variable "postgres_admin_password" {
  description = "Bootstrap PostgreSQL password. Supply from CI and store Terraform state in an encrypted remote backend."
  type        = string
  sensitive   = true
  nullable    = false

  validation {
    condition     = length(var.postgres_admin_password) >= 16
    error_message = "postgres_admin_password must contain at least 16 characters."
  }
}

variable "api_image" {
  description = "Immutable API image reference, ideally by digest. Empty skips Container App creation."
  type        = string
  default     = ""
}

variable "api_audience" {
  description = "Microsoft Entra application ID URI accepted by the query API."
  type        = string
  default     = "api://enterprise-transaction-hub"
}

variable "api_required_scope" {
  description = "Delegated scope required by the query API."
  type        = string
  default     = "Transactions.Read"
}

variable "api_unrestricted_role" {
  description = "Entra application role allowed to query across customer scopes."
  type        = string
  default     = "Transactions.Read.All"
}

variable "api_customer_ids_claim" {
  description = "Entra access-token claim containing the caller's authorized customer IDs."
  type        = string
  default     = "customer_ids"
}

variable "api_freshness_threshold_seconds" {
  description = "Age after which API aggregate metadata marks a projection stale."
  type        = number
  default     = 900

  validation {
    condition     = var.api_freshness_threshold_seconds >= 60 && var.api_freshness_threshold_seconds <= 86400
    error_message = "api_freshness_threshold_seconds must be between 60 and 86400."
  }
}

variable "enable_vnet_ingress" {
  description = "Expose the API through the Container Apps environment's private load balancer. This does not create public Internet ingress."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional governance tags."
  type        = map(string)
  default     = {}
}
