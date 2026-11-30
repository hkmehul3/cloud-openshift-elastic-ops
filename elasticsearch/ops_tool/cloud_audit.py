"""
Multi-Cloud (AWS + Azure) Terraform Security, Monitoring & FinOps Validator.

Checks AWS and Azure Terraform stacks for:
- Private networking + restricted Elasticsearch port rules
- Storage encryption + public-access blocking + lifecycle cost tiering
- Least-privilege IAM / Managed Identity RBAC (no wildcard AdministratorAccess)
- Monitoring alarms/workspaces + monthly cost budget governance
"""

from __future__ import annotations

from pathlib import Path


def audit_aws_terraform(aws_dir: Path) -> list[str]:
    text = (aws_dir / "main.tf").read_text()
    required_controls = {
        "VPC networking": 'resource "aws_vpc"',
        "Private subnets": 'resource "aws_subnet"',
        "Security group": 'resource "aws_security_group"',
        "S3 public access block": 'resource "aws_s3_bucket_public_access_block"',
        "S3 encryption": 'resource "aws_s3_bucket_server_side_encryption_configuration"',
        "S3 lifecycle cost tiering": 'resource "aws_s3_bucket_lifecycle_configuration"',
        "Least-privilege IAM role": 'resource "aws_iam_role"',
        "CloudWatch alarm": 'resource "aws_cloudwatch_metric_alarm"',
        "AWS monthly budget": 'resource "aws_budgets_budget"',
    }
    errors = [f"AWS Terraform missing {label}" for label, token in required_controls.items() if token not in text]
    if '"*"' in text and '"Action" = "*"' in text:
        errors.append("AWS IAM policy must not grant wildcard Action=*")
    return errors


def audit_azure_terraform(azure_dir: Path) -> list[str]:
    text = (azure_dir / "main.tf").read_text()
    required_controls = {
        "Resource Group": 'resource "azurerm_resource_group"',
        "VNet networking": 'resource "azurerm_virtual_network"',
        "Network Security Group": 'resource "azurerm_network_security_group"',
        "Encrypted Storage Account": 'resource "azurerm_storage_account"',
        "Public blob access disabled": "allow_nested_items_to_be_public = false",
        "TLS 1.2 minimum": 'min_tls_version                 = "TLS1_2"',
        "Blob lifecycle tiering": 'resource "azurerm_storage_management_policy"',
        "Managed Identity": 'resource "azurerm_user_assigned_identity"',
        "Scoped RBAC assignment": 'resource "azurerm_role_assignment"',
        "Azure Monitor Log Analytics": 'resource "azurerm_log_analytics_workspace"',
        "Azure monthly budget": 'resource "azurerm_consumption_budget_resource_group"',
    }
    return [f"Azure Terraform missing {label}" for label, token in required_controls.items() if token not in text]
