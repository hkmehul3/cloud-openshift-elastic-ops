variable "location" {
  type    = string
  default = "germanywestcentral"
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "project_prefix" {
  type    = string
  default = "rsplatform"
}

variable "cost_center" {
  type    = string
  default = "cloud-platform-ops"
}

variable "vnet_cidr" {
  type    = string
  default = "10.30.0.0/16"
}

variable "worker_subnet_cidr" {
  type    = string
  default = "10.30.1.0/24"
}

variable "elastic_subnet_cidr" {
  type    = string
  default = "10.30.2.0/24"
}

variable "monthly_budget_eur" {
  type    = number
  default = 1500
}
