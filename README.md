# Cloud, OpenShift & Elasticsearch Platform Ops Lab

A production-shaped infrastructure and platform engineering repository covering **multi-cloud IaC (Azure & AWS)**, **OpenShift platform administration & security**, and **Elasticsearch cluster operations, ILM, tuning, monitoring, and backup/recovery**.

---

## Architecture

```mermaid
flowchart TB
    subgraph MultiCloud["Multi-Cloud Infrastructure (Terraform IaC)"]
        AWS["AWS Landing Zone<br/>VPC · Private Subnets · SGs · IAM<br/>S3 Snapshots (IA/Glacier) · CloudWatch · Budgets"]
        AZ["Azure Landing Zone<br/>VNet · NSGs · Managed Identity RBAC<br/>ZRS Blob Snapshots (Cool/Archive) · Log Analytics · Budgets"]
    end

    subgraph OCP["OpenShift Platform (elastic-platform-prod)"]
        ROUTE["OpenShift Route<br/>(Edge TLS + HSTS Redirect)"] --> GW["search-gateway Deployment<br/>(Non-Root SCC · HPA · PDB · Anti-Affinity)"]
        NP["Zero-Trust NetworkPolicy<br/>(Default Deny + Scoped 9200/9300)"] -.-> GW
        GW --> ES["3-Node Elasticsearch StatefulSet<br/>(PVCs · PodAntiAffinity · PDB)"]
    end

    subgraph ESOps["Elasticsearch Ops & Governance"]
        ILM["ILM Policy<br/>Hot (30GB/1d) -> Warm (Shrink/Forcemerge) -> Cold -> Delete (30d)"]
        SLM["SLM Snapshot Policy<br/>Daily Backup -> S3 / Azure Blob + Non-Destructive Restore"]
        CLI["Python Ops & Audit Toolkit<br/>Health Triage · Unassigned Shard Explain · Live Bulk/Search Tuning"]
    end

    AWS --> SLM
    AZ --> SLM
    ES --> ILM
    CLI --> ES
```

---

## What's Inside

1. **AWS & Azure Cloud Infrastructure (`terraform/aws/`, `terraform/azure/`):**
   - Private VPC/VNet networking, Security Groups / NSGs restricting Elasticsearch (`9200`/`9300`) to internal worker CIDRs.
   - Least-privilege IAM Role (AWS) & User-Assigned Managed Identity + scoped `Storage Blob Data Contributor` RBAC (Azure).
   - Encrypted object storage for Elasticsearch snapshots with automated cost-tiering lifecycle rules (`Standard -> IA/Cool -> Glacier/Archive -> Expire`).
   - Monitoring & FinOps governance: CloudWatch alarms, Azure Log Analytics workspace, and monthly budget caps.
2. **OpenShift Platform Administration (`openshift/`):**
   - Hardened `SecurityContextConstraints` (`MustRunAsRange`, non-privileged, `drop: [ALL]`, `runtime/default` seccomp) + RBAC.
   - `ResourceQuota`, `LimitRange`, `PodDisruptionBudget` (`minAvailable: 2`), `HorizontalPodAutoscaler`, and `podAntiAffinity`.
   - Zero-trust `NetworkPolicy` (default-deny ingress + explicit OpenShift ingress router & ES 9200/9300 allow rules).
   - Edge TLS `Route` with HSTS & HTTP-to-HTTPS redirect + 3-node OpenShift-safe Elasticsearch `StatefulSet`.
   - Operational runbook: `openshift/runbooks/cluster-upgrade-and-triage.md` (`oc adm upgrade`, `oc get co/mcp/pdb`, SCC/Route triage).
3. **Elasticsearch Cluster Operations, Tuning & Backup/Recovery (`elasticsearch/`):**
   - **ILM (`policies/ilm-logs-policy.json`):** Hot rollover (`30gb`/`1d`) -> Warm (`shrink`, `forcemerge` to 1 segment, `readonly`) -> Cold -> Delete (`30d`).
   - **Tuned Composable Template (`policies/index-template-app-logs.json`):** `dynamic: strict` (prevents mapping explosion), `refresh_interval: 30s`, `best_compression`, async translog, tuned primary shards & replicas.
   - **SLM Snapshot Policy (`policies/slm-snapshot-policy.json`):** Daily scheduled snapshots with 30-day / min-7 retention.
   - **Python Ops & Audit Suite (`elasticsearch/ops_tool/`):** Cluster health triage + `_cluster/allocation/explain`, rolling-restart allocation pause/resume, bulk vs. search index tuning, snapshot backup & non-destructive rename-pattern restore, plus automated OpenShift & Terraform compliance auditors.

---

## Running Tests & Verification

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Verify Terraform formatting across AWS & Azure
terraform fmt -check -recursive terraform/

# Run full Elasticsearch REST Ops, OpenShift Security & Multi-Cloud Audit suite
pytest -v
```

### Boot Local 2-Node Elasticsearch Cluster
```bash
cd elasticsearch
docker compose up -d
```
