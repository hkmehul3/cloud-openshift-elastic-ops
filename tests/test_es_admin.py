import json
from pathlib import Path
from typing import Any

import httpx

from elasticsearch.ops_tool.es_admin import ElasticsearchOpsClient

REPO_ROOT = Path(__file__).resolve().parents[1]
POLICIES_DIR = REPO_ROOT / "elasticsearch" / "policies"


class FakeElasticsearchCluster:
    """In-memory Elasticsearch REST API state machine for deterministic ops verification."""

    def __init__(self, status: str = "yellow", unassigned_shards: int = 1) -> None:
        self.status = status
        self.unassigned_shards = unassigned_shards
        self.allocation_mode = "all"
        self.ilm_policies: dict[str, Any] = {}
        self.templates: dict[str, Any] = {}
        self.slm_policies: dict[str, Any] = {}
        self.index_settings: dict[str, Any] = {}
        self.snapshots: dict[str, Any] = {}
        self.restored: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body = json.loads(request.content.decode()) if request.content else {}

        if method == "GET" and path == "/_cluster/health":
            return httpx.Response(
                200,
                json={
                    "cluster_name": "rs-prod-es",
                    "status": self.status,
                    "number_of_nodes": 3,
                    "unassigned_shards": self.unassigned_shards,
                },
            )

        if method == "GET" and path == "/_cat/shards":
            return httpx.Response(
                200,
                json=[
                    {"index": "platform-logs-000001", "shard": "0", "prirep": "p", "state": "STARTED"},
                    {"index": "platform-logs-000001", "shard": "0", "prirep": "r", "state": "UNASSIGNED"},
                ],
            )

        if method == "POST" and path == "/_cluster/allocation/explain":
            return httpx.Response(
                200,
                json={
                    "index": body["index"],
                    "shard": body["shard"],
                    "primary": body["primary"],
                    "current_state": "unassigned",
                    "unassigned_info": {"reason": "ALLOCATION_FAILED", "details": "disk watermark exceeded"},
                },
            )

        if method == "PUT" and path == "/_cluster/settings":
            self.allocation_mode = body["persistent"]["cluster.routing.allocation.enable"]
            return httpx.Response(200, json={"acknowledged": True, "persistent": body["persistent"]})

        if method == "PUT" and path.startswith("/_ilm/policy/"):
            self.ilm_policies[path.split("/")[-1]] = body
            return httpx.Response(200, json={"acknowledged": True})

        if method == "PUT" and path.startswith("/_index_template/"):
            self.templates[path.split("/")[-1]] = body
            return httpx.Response(200, json={"acknowledged": True})

        if method == "PUT" and path.startswith("/_slm/policy/"):
            self.slm_policies[path.split("/")[-1]] = body
            return httpx.Response(200, json={"acknowledged": True})

        if method == "PUT" and path.endswith("/_settings"):
            idx = path.strip("/").split("/")[0]
            self.index_settings[idx] = body["index"]
            return httpx.Response(200, json={"acknowledged": True})

        if method == "PUT" and path.startswith("/_snapshot/"):
            snap_name = path.split("/")[-1]
            self.snapshots[snap_name] = body
            return httpx.Response(200, json={"snapshot": {"snapshot": snap_name, "state": "SUCCESS"}})

        if method == "POST" and path.endswith("/_restore"):
            self.restored.append(body)
            return httpx.Response(200, json={"snapshot": {"indices": ["restored_platform-logs-000001"]}})

        return httpx.Response(404, json={"error": f"unhandled {method} {path}"})


def test_cluster_triage_explains_unassigned_shards():
    fake = FakeElasticsearchCluster(status="yellow", unassigned_shards=1)
    client = ElasticsearchOpsClient(transport=httpx.MockTransport(fake.handler))

    report = client.triage_cluster()
    assert report.cluster_name == "rs-prod-es"
    assert report.status == "yellow"
    assert report.unassigned_shards == 1
    assert len(report.allocation_explanations) == 1
    assert "watermark" in report.allocation_explanations[0]["unassigned_info"]["details"]
    assert any("WARNING" in a for a in report.recommended_actions)


def test_rolling_restart_allocation_and_bulk_tuning():
    fake = FakeElasticsearchCluster(status="green", unassigned_shards=0)
    client = ElasticsearchOpsClient(transport=httpx.MockTransport(fake.handler))

    client.set_rolling_restart_allocation(enabled=False)
    assert fake.allocation_mode == "primaries"
    client.set_rolling_restart_allocation(enabled=True)
    assert fake.allocation_mode == "all"

    client.tune_for_bulk_ingest("platform-logs-000001", enable_bulk_mode=True)
    assert fake.index_settings["platform-logs-000001"] == {"refresh_interval": "-1", "number_of_replicas": 0}

    client.tune_for_bulk_ingest("platform-logs-000001", enable_bulk_mode=False)
    assert fake.index_settings["platform-logs-000001"] == {"refresh_interval": "30s", "number_of_replicas": 1}


def test_apply_ilm_template_slm_and_snapshot_backup_restore():
    fake = FakeElasticsearchCluster(status="green", unassigned_shards=0)
    client = ElasticsearchOpsClient(transport=httpx.MockTransport(fake.handler))

    res = client.apply_lifecycle_and_templates(POLICIES_DIR)
    assert res["ilm"]["acknowledged"] is True
    assert res["template"]["acknowledged"] is True
    assert res["slm"]["acknowledged"] is True

    # Verify ILM hot->warm->cold->delete phases and strict mapping protection
    ilm_phases = fake.ilm_policies["platform-logs-ilm"]["policy"]["phases"]
    assert {"hot", "warm", "cold", "delete"}.issubset(ilm_phases.keys())
    assert fake.templates["platform-logs-template"]["template"]["mappings"]["dynamic"] == "strict"

    snap = client.trigger_snapshot_backup("cloud_snapshot_repo", "snap-2026-11-30", ["platform-logs-*"])
    assert snap["snapshot"]["state"] == "SUCCESS"

    restored = client.restore_snapshot("cloud_snapshot_repo", "snap-2026-11-30", rename_prefix="dr_")
    assert fake.restored[0]["rename_replacement"] == "dr_$1"
    assert "restored_platform-logs-000001" in restored["snapshot"]["indices"]
