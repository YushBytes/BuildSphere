"""Sandbox job contract v1: deny-by-default validation. Nothing executes these specs."""

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.boom.sandbox_contract import SandboxJobSpec

U = "0f0f0f0f-0000-4000-8000-00000000000{}"
SHA = "a" * 64


def spec(**overrides):
    data = {
        "job_id": U.format(1),
        "organization_id": U.format(2),
        "project_id": U.format(3),
        "run_id": U.format(4),
        "task_id": U.format(5),
        "image": {"reference": f"registry.local/builder@sha256:{SHA}"},
        "command": ["python", "-m", "build"],
        "limits": {
            "wall_clock_seconds": 60,
            "cpu_millicores": 500,
            "memory_mib": 256,
            "max_processes": 32,
            "disk_mib": 256,
            "max_output_bytes": 1024,
        },
        "inputs": [{"artifact_id": U.format(6), "sha256": SHA, "mount_path": "spec/plan.json"}],
        "outputs": [{"path": "report.json", "name": "report", "media_type": "application/json", "max_bytes": 512}],
    }
    data.update(overrides)
    return SandboxJobSpec.model_validate(data)


def test_a_valid_spec_is_deny_by_default():
    job = spec()
    assert job.network.mode == "none" and job.security.read_only_root_filesystem and not job.security.host_mounts


@pytest.mark.parametrize(
    "overrides",
    [
        {"image": {"reference": "registry.local/builder:latest"}},  # mutable tag
        {"inputs": [{"artifact_id": U.format(6), "sha256": SHA, "mount_path": "../etc/passwd"}]},
        {"inputs": [{"artifact_id": U.format(6), "sha256": SHA, "mount_path": "/abs"}]},
        {"environment": {"API_KEY": "sk-123"}},
        {"network": {"mode": "none", "egress_allowlist": ["example.com:443"]}},
        {"network": {"mode": "allowlist"}},
        {"security": {"run_as_non_root": False}},
        {"security": {"host_mounts": True}},
        {
            "limits": {
                "wall_clock_seconds": 0,
                "cpu_millicores": 500,
                "memory_mib": 256,
                "max_processes": 32,
                "disk_mib": 256,
                "max_output_bytes": 1024,
            }
        },
        {"outputs": [{"path": "big", "name": "b", "media_type": "x/y", "max_bytes": 2048}]},
        {"organization_id": "../other-tenant"},
        {"unexpected": True},
    ],
)
def test_unsafe_specs_are_rejected(overrides):
    with pytest.raises(ValidationError):
        spec(**overrides)


def test_only_the_sandbox_backend_starts_processes():
    """
    Phase 6: the sandbox contract is consumed by the control plane (src/sandbox) and its Boom workflows
    (src/workflows), and exactly one module may start processes: the Docker backend, which only ever runs the
    `docker` CLI to drive isolated containers. Nothing else imports subprocess/os.system-like facilities.
    """
    root = Path(__file__).resolve().parents[2] / "src"
    allowed_contract = ("src/sandbox/", "src/workflows/", "src/boom/sandbox_contract.py")
    for path in root.rglob("*.py"):
        rel = path.relative_to(root.parent).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "src.boom.sandbox_contract":
                assert rel.startswith(allowed_contract), f"{rel} imports the sandbox contract"
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
            if any(n.split(".")[0] in ("subprocess", "docker", "pty", "pexpect") for n in names):
                assert rel == "src/sandbox/docker_backend.py", f"{rel} imports a process execution module"
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("system", "popen", "execv", "execve", "spawnv", "fork")
                and getattr(node.func.value, "id", None) == "os"
            ):
                pytest.fail(f"{rel} calls os.{node.func.attr}")
