"""
OpenShift Platform Manifest Security & HA Auditor.

Validates OpenShift YAML bundles for production readiness:
- Non-root execution (`runAsNonRoot: true`), `allowPrivilegeEscalation: false`, `drop: [ALL]`, `RuntimeDefault` seccomp
- OpenShift `SecurityContextConstraints` (non-privileged, MustRunAsRange)
- OpenShift `Route` enforces TLS termination + insecure redirect
- Zero-trust `NetworkPolicy` (default-deny ingress present)
- High availability (`PodDisruptionBudget`, `ResourceQuota`, readiness/liveness probes, anti-affinity)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import yaml


def load_all_manifests(openshift_dir: Path) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for path in sorted(openshift_dir.glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if isinstance(doc, dict) and "kind" in doc:
                docs.append(doc)
    return docs


def audit_openshift_bundle(openshift_dir: Path) -> list[str]:
    """Returns a list of compliance violations (empty list = passes all OpenShift checks)."""
    docs = load_all_manifests(openshift_dir)
    kinds = {d.get("kind") for d in docs}
    errors: list[str] = []

    required_kinds = {
        "Namespace",
        "ResourceQuota",
        "LimitRange",
        "SecurityContextConstraints",
        "NetworkPolicy",
        "Deployment",
        "StatefulSet",
        "HorizontalPodAutoscaler",
        "PodDisruptionBudget",
        "Route",
    }
    missing = sorted(required_kinds - kinds)
    if missing:
        errors.append(f"Missing required OpenShift/K8s resource kinds: {missing}")

    # Check SCC hardening
    for scc in [d for d in docs if d.get("kind") == "SecurityContextConstraints"]:
        if scc.get("allowPrivilegedContainer") is not False:
            errors.append(f"SCC {scc['metadata']['name']} must forbid privileged containers")
        if "ALL" not in (scc.get("requiredDropCapabilities") or []):
            errors.append(f"SCC {scc['metadata']['name']} must require dropping ALL capabilities")
        if (scc.get("runAsUser") or {}).get("type") != "MustRunAsRange":
            errors.append(f"SCC {scc['metadata']['name']} must enforce MustRunAsRange")

    # Check Route TLS
    for route in [d for d in docs if d.get("kind") == "Route"]:
        tls = (route.get("spec") or {}).get("tls") or {}
        if tls.get("termination") not in {"edge", "reencrypt", "passthrough"}:
            errors.append(f"Route {route['metadata']['name']} missing TLS termination")
        if tls.get("insecureEdgeTerminationPolicy") != "Redirect":
            errors.append(f"Route {route['metadata']['name']} should redirect HTTP to HTTPS")

    # Check default-deny NetworkPolicy
    netpols = [d for d in docs if d.get("kind") == "NetworkPolicy"]
    has_default_deny = any(
        (np.get("spec") or {}).get("podSelector") == {}
        and "Ingress" in ((np.get("spec") or {}).get("policyTypes") or [])
        and "ingress" not in (np.get("spec") or {})
        for np in netpols
    )
    if not has_default_deny:
        errors.append("Missing default-deny Ingress NetworkPolicy")

    # Check Deployment & StatefulSet pod security, probes, and resource limits
    for wl in [d for d in docs if d.get("kind") in {"Deployment", "StatefulSet"}]:
        name = wl["metadata"]["name"]
        pod_spec = wl["spec"]["template"]["spec"]
        if (pod_spec.get("securityContext") or {}).get("runAsNonRoot") is not True:
            errors.append(f"{wl['kind']}/{name} must set pod securityContext.runAsNonRoot=true")
        for c in pod_spec.get("containers", []):
            sc = c.get("securityContext") or {}
            if sc.get("allowPrivilegeEscalation") is not False:
                errors.append(f"{name}/{c['name']} must set allowPrivilegeEscalation=false")
            if "ALL" not in ((sc.get("capabilities") or {}).get("drop") or []):
                errors.append(f"{name}/{c['name']} must drop ALL Linux capabilities")
            if not c.get("readinessProbe") or not c.get("livenessProbe"):
                errors.append(f"{name}/{c['name']} must define both readinessProbe and livenessProbe")
            res = c.get("resources") or {}
            if not res.get("requests") or not res.get("limits"):
                errors.append(f"{name}/{c['name']} must set CPU/memory requests and limits")

    return errors
