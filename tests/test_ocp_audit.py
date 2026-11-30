from pathlib import Path

from elasticsearch.ops_tool.ocp_audit import audit_openshift_bundle, load_all_manifests

REPO_ROOT = Path(__file__).resolve().parents[1]
OPENSHIFT_DIR = REPO_ROOT / "openshift"


def test_openshift_manifests_pass_security_and_ha_audit():
    violations = audit_openshift_bundle(OPENSHIFT_DIR)
    assert violations == [], f"OpenShift audit violations: {violations}"


def test_openshift_elasticsearch_statefulset_enforces_quorum_and_anti_affinity():
    docs = load_all_manifests(OPENSHIFT_DIR)
    sts = next(d for d in docs if d["kind"] == "StatefulSet" and d["metadata"]["name"] == "elasticsearch")
    assert sts["spec"]["replicas"] == 3
    anti = sts["spec"]["template"]["spec"]["affinity"]["podAntiAffinity"]
    assert "requiredDuringSchedulingIgnoredDuringExecution" in anti

    pdb = next(d for d in docs if d["kind"] == "PodDisruptionBudget" and d["metadata"]["name"] == "elasticsearch-pdb")
    assert pdb["spec"]["minAvailable"] == 2
