output "resource_group_name" {
  value = azurerm_resource_group.platform.name
}

output "vnet_id" {
  value = azurerm_virtual_network.platform.id
}

output "snapshot_storage_account" {
  value = azurerm_storage_account.snapshots.name
}

output "log_analytics_workspace_id" {
  value = azurerm_log_analytics_workspace.ops.id
}
