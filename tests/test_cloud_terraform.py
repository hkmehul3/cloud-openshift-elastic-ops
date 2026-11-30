from pathlib import Path
import shutil
import subprocess

from elasticsearch.ops_tool.cloud_audit import audit_aws_terraform, audit_azure_terraform

REPO_ROOT = Path(__file__).resolve().parents[1]
TF_DIR = REPO_ROOT / "terraform"


def test_aws_terraform_meets_security_monitoring_and_cost_controls():
    assert audit_aws_terraform(TF_DIR / "aws") == []


def test_azure_terraform_meets_security_monitoring_and_cost_controls():
    assert audit_azure_terraform(TF_DIR / "azure") == []


def test_terraform_files_are_canonically_formatted():
    tf_bin = shutil.which("terraform") or "/opt/homebrew/bin/terraform"
    if not Path(tf_bin).exists():
        return
    res = subprocess.run(
        [tf_bin, "fmt", "-check", "-recursive", str(TF_DIR)],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Run `terraform fmt -recursive terraform/`. Diff:\n{res.stdout}\n{res.stderr}"
