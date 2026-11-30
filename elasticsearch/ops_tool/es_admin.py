"""
Production Elasticsearch Administration, Troubleshooting, Tuning & Backup/Recovery Client.

Covers core daily operational tasks:
- Cluster health triage (`_cluster/health`, `_cat/shards`, `_cluster/allocation/explain`)
- Safe rolling-restart shard allocation pause/resume (`_cluster/settings`)
- Index Lifecycle Management (`_ilm/policy`), composable templates (`_index_template`), SLM (`_slm/policy`)
- Live bulk-indexing vs. search performance tuning (`refresh_interval`, `number_of_replicas`)
- Snapshot repository registration, backup creation (`_snapshot/...?wait_for_completion=true`), and restore
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import httpx


@dataclass
class ClusterTriageReport:
    cluster_name: str
    status: str  # green | yellow | red
    number_of_nodes: int
    unassigned_shards: int
    allocation_explanations: list[dict[str, Any]]
    recommended_actions: list[str]


class ElasticsearchOpsClient:
    """Thin, zero-magic REST client for Elasticsearch cluster ops & automation."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:9200",
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport

    def _req(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | list[Any]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout, transport=self._transport) as client:
            resp = client.request(method, path, json=body)
            resp.raise_for_status()
            return resp.json()

    def triage_cluster(self) -> ClusterTriageReport:
        """Inspect cluster health, locate unassigned shards, and run allocation explain diagnostics."""
        health = self._req("GET", "/_cluster/health")
        assert isinstance(health, dict)

        status = str(health.get("status", "unknown"))
        unassigned = int(health.get("unassigned_shards", 0))
        explanations: list[dict[str, Any]] = []
        actions: list[str] = []

        if unassigned > 0:
            shards = self._req("GET", "/_cat/shards?format=json")
            if isinstance(shards, list):
                for s in shards:
                    if s.get("state") == "UNASSIGNED":
                        exp = self._req(
                            "POST",
                            "/_cluster/allocation/explain",
                            body={
                                "index": s["index"],
                                "shard": int(s["shard"]),
                                "primary": s.get("prirep") == "p",
                            },
                        )
                        if isinstance(exp, dict):
                            explanations.append(exp)

        if status == "red":
            actions.append("CRITICAL: Primary shard(s) unassigned. Check disk watermarks (>85%/90%), node OOM, or restore from latest SLM snapshot.")
        elif status == "yellow":
            actions.append("WARNING: Replica shard(s) unassigned. Verify node count >= number_of_replicas + 1 and check allocation filters.")
        else:
            actions.append("Cluster GREEN: All primary and replica shards allocated cleanly.")

        return ClusterTriageReport(
            cluster_name=str(health.get("cluster_name", "unknown")),
            status=status,
            number_of_nodes=int(health.get("number_of_nodes", 0)),
            unassigned_shards=unassigned,
            allocation_explanations=explanations,
            recommended_actions=actions,
        )

    def set_rolling_restart_allocation(self, enabled: bool) -> dict[str, Any]:
        """Pause non-primary shard allocation before OpenShift/OS node drain, then re-enable after."""
        mode = "all" if enabled else "primaries"
        res = self._req(
            "PUT",
            "/_cluster/settings",
            body={"persistent": {"cluster.routing.allocation.enable": mode}},
        )
        assert isinstance(res, dict)
        return res

    def apply_lifecycle_and_templates(self, policies_dir: Path) -> dict[str, Any]:
        """Apply ILM policy, composable index template, and SLM snapshot policy idempotently."""
        ilm = json.loads((policies_dir / "ilm-logs-policy.json").read_text())
        tpl = json.loads((policies_dir / "index-template-app-logs.json").read_text())
        slm = json.loads((policies_dir / "slm-snapshot-policy.json").read_text())

        r_ilm = self._req("PUT", "/_ilm/policy/platform-logs-ilm", body=ilm)
        r_tpl = self._req("PUT", "/_index_template/platform-logs-template", body=tpl)
        r_slm = self._req("PUT", "/_slm/policy/daily-platform-snapshots", body=slm)
        return {"ilm": r_ilm, "template": r_tpl, "slm": r_slm}

    def tune_for_bulk_ingest(self, index_name: str, enable_bulk_mode: bool) -> dict[str, Any]:
        """Toggle high-throughput bulk ingest mode (-1 refresh, 0 replicas) vs. production search mode."""
        settings = (
            {"index": {"refresh_interval": "-1", "number_of_replicas": 0}}
            if enable_bulk_mode
            else {"index": {"refresh_interval": "30s", "number_of_replicas": 1}}
        )
        res = self._req("PUT", f"/{index_name}/_settings", body=settings)
        assert isinstance(res, dict)
        return res

    def trigger_snapshot_backup(self, repo: str, snapshot_name: str, indices: list[str]) -> dict[str, Any]:
        """Trigger synchronous snapshot backup to S3/Azure/FS snapshot repository."""
        res = self._req(
            "PUT",
            f"/_snapshot/{repo}/{snapshot_name}?wait_for_completion=true",
            body={
                "indices": ",".join(indices),
                "ignore_unavailable": True,
                "include_global_state": False,
            },
        )
        assert isinstance(res, dict)
        return res

    def restore_snapshot(self, repo: str, snapshot_name: str, rename_prefix: str = "restored_") -> dict[str, Any]:
        """Restore snapshot with non-destructive rename pattern to avoid colliding with live indices."""
        res = self._req(
            "POST",
            f"/_snapshot/{repo}/{snapshot_name}/_restore?wait_for_completion=true",
            body={
                "include_global_state": False,
                "rename_pattern": "(.+)",
                "rename_replacement": f"{rename_prefix}$1",
            },
        )
        assert isinstance(res, dict)
        return res
