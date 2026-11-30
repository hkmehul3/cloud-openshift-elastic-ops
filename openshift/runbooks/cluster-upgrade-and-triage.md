# OpenShift Platform Upgrade & Troubleshooting Runbook

## 1. Pre-Upgrade Health Checklist (`oc` CLI)
```bash
# Verify all ClusterOperators are Available=True, Progressing=False, Degraded=False
oc get clusteroperators

# Verify MachineConfigPools (master & worker) are updated and not degraded
oc get mcp

# Verify PodDisruptionBudgets allow safe worker draining (no 0-allowed-disruptions blockers)
oc get pdb -A

# Check etcd quorum and API server latency before starting upgrade
oc get pods -n openshift-etcd
oc adm upgrade
```

## 2. Executing a Controlled OpenShift Upgrade
```bash
# Pin channel and trigger verified release upgrade
oc adm upgrade channel stable-4.16
oc adm upgrade --to-latest=true

# Monitor upgrade progress across ClusterVersion and MachineConfigPools
watch -n 15 'oc get clusterversion; oc get co | grep -v "True.*False.*False"; oc get mcp'
```

## 3. Common OpenShift Incident Triage Playbook

| Symptom | Root Cause Check | Resolution |
| :--- | :--- | :--- |
| **Pod stuck in `CreateContainerConfigError` / permission denied on volume** | OpenShift runs containers with a **random non-root UID** assigned from the namespace range (`restricted-v2` SCC). | Ensure image files are group-writable by GID `0` (`chgrp -R 0 /app && chmod -R g=u /app`), drop `ALL` capabilities, and avoid `runAsUser: 0`. |
| **Route returns `503 Service Unavailable`** | Label selector mismatch on `Service`, failing `readinessProbe`, or `NetworkPolicy` blocking `openshift-ingress` router namespace. | Verify `oc get endpoints`, check pod readiness logs (`oc logs --previous`), and verify `NetworkPolicy` allows `policy-group.network.openshift.io/ingress`. |
| **Node stuck `SchedulingDisabled` during upgrade** | Blocking `PodDisruptionBudget` (`ALLOWED DISRUPTIONS = 0`) or local emptyDir/PVC lock. | Inspect `oc describe node <node>` and `oc get pdb -A`; temporarily scale stateless replicas above `minAvailable` or safely drain Elasticsearch after disabling shard allocation (`PUT _cluster/settings`). |
| **Need Red Hat support bundle** | Cluster-wide diagnostics needed for post-mortem or escalation. | Run `oc adm must-gather --dest-dir=./must-gather-out`. |
