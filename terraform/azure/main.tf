terraform {
  required_version = ">= 1.6.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.5"
    }
  }
}

provider "azurerm" {
  features {}
}

# --- Resource Group ---
resource "azurerm_resource_group" "platform" {
  name     = "${var.project_prefix}-${var.environment}-rg"
  location = var.location
  tags = {
    Environment = var.environment
    ManagedBy   = "Terraform"
    CostCenter  = var.cost_center
  }
}

# --- Networking (VNet, Subnets, NSG) ---
resource "azurerm_virtual_network" "platform" {
  name                = "${var.project_prefix}-vnet"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  address_space       = [var.vnet_cidr]
}

resource "azurerm_subnet" "openshift_workers" {
  name                 = "snet-openshift-workers"
  resource_group_name  = azurerm_resource_group.platform.name
  virtual_network_name = azurerm_virtual_network.platform.name
  address_prefixes     = [var.worker_subnet_cidr]
}

resource "azurerm_subnet" "elasticsearch_data" {
  name                 = "snet-elasticsearch-data"
  resource_group_name  = azurerm_resource_group.platform.name
  virtual_network_name = azurerm_virtual_network.platform.name
  address_prefixes     = [var.elastic_subnet_cidr]
}

resource "azurerm_network_security_group" "elasticsearch" {
  name                = "${var.project_prefix}-es-nsg"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name

  security_rule {
    name                       = "AllowOpenShiftToElastic9200"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "9200"
    source_address_prefix      = var.worker_subnet_cidr
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "DenyAllOtherInbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

# --- Storage (Encrypted Blob Container + Lifecycle Tiering) ---
resource "azurerm_storage_account" "snapshots" {
  name                            = replace("${var.project_prefix}${var.environment}esbak", "-", "")
  resource_group_name             = azurerm_resource_group.platform.name
  location                        = azurerm_resource_group.platform.location
  account_tier                    = "Standard"
  account_replication_type        = "ZRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
}

resource "azurerm_storage_management_policy" "snapshot_lifecycle" {
  storage_account_id = azurerm_storage_account.snapshots.id
  rule {
    name    = "es-snapshot-cost-tiering"
    enabled = true
    filters {
      blob_types = ["blockBlob"]
    }
    actions {
      base_blob {
        tier_to_cool_after_days_since_modification_greater_than    = 30
        tier_to_archive_after_days_since_modification_greater_than = 90
        delete_after_days_since_modification_greater_than          = 365
      }
    }
  }
}

# --- Identity & RBAC (Managed Identity with Scoped Storage Blob Contributor) ---
resource "azurerm_user_assigned_identity" "elastic_ops" {
  name                = "${var.project_prefix}-es-identity"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
}

resource "azurerm_role_assignment" "snapshot_blob_contributor" {
  scope                = azurerm_storage_account.snapshots.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.elastic_ops.principal_id
}

# --- Monitoring & Cost Governance (Log Analytics + Budget) ---
resource "azurerm_log_analytics_workspace" "ops" {
  name                = "${var.project_prefix}-logs-ws"
  location            = azurerm_resource_group.platform.location
  resource_group_name = azurerm_resource_group.platform.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_consumption_budget_resource_group" "monthly_cap" {
  name              = "${var.project_prefix}-monthly-budget"
  resource_group_id = azurerm_resource_group.platform.id
  amount            = var.monthly_budget_eur
  time_grain        = "Monthly"
  time_period {
    start_date = "2026-01-01T00:00:00Z"
  }
}
