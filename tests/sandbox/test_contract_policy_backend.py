"""Contract v1.1, fail-closed configuration, request policy, docker argument hardening, workspaces, collection."""

import io
import subprocess
import sys
import tarfile

import pytest
from pydantic import ValidationError

from src import config as config_module
from src.boom.sandbox_contract import SandboxJobSpec
from src.sandbox import service as sandbox
from src.sandbox import workspace as workspaces
from src.sandbox.docker_backend import DockerBackend, _client_env
from src.sandbox.fake_backend import FakeBackend
from src.sandbox.runtime import BOOTSTRAP, PreparedJob, RuntimeUnavailable

from .conftest import make_snapshot

U = "0f0f0f0f-0000-4000-8000-00000000000{}"
DIGEST = "python@sha256:" + "a" * 64


def test_result_collection_drains_docker_diagnostics_without_retaining_their_content(monkeypatch):
    popen = subprocess.Popen

    def mock_docker(_args, **kwargs):
        return popen(
            [
                sys.executable,
                "-c",
                "import sys; sys.stderr.buffer.write(b'x' * 262144); sys.stdout.buffer.write(b'result')",
            ],
            **kwargs,
        )

    backend = DockerBackend(runtime="runsc", profile="hardened")
    monkeypatch.setattr(subprocess, "Popen", mock_docker)
    monkeypatch.setattr(backend, "_inspect_state", lambda _job: {"ExitCode": 0})
    result = backend._run_container(_prepared(wall_clock_seconds=5), lambda: False, False)
    assert result.status == "completed"
    assert result.result_tar == b"result"
    assert result.resources["collection"] == {
        "docker_exit_code": 0,
        "container_exit_code": 0,
        "stdout_bytes": 6,
        "stderr_bytes": 262144,
        "streams_drained": True,
    }


def _spec(**overrides):
    data = {
        "schema_version": "1.1",
        "job_id": U.format(1),
        "organization_id": U.format(2),
        "project_id": U.format(3),
        "run_id": U.format(4),
        "task_id": U.format(5),
        "image": {"reference": DIGEST},
        "command": ["pytest", "-q"],
        "limits": {
            "wall_clock_seconds": 60,
            "cpu_millicores": 500,
            "memory_mib": 256,
            "max_processes": 32,
            "disk_mib": 64,
            "max_output_bytes": 1024,
        },
        "workspace": {"workspace_id": U.format(6), "revision_sha256": "b" * 64},
        "runtime_profile": "hardened",
        "purpose": "test",
    }
    data.update(overrides)
    return SandboxJobSpec.model_validate(data)


def _prepared(**overrides):
    values = dict(
        job_id=U.format(1),
        organization_id=U.format(2),
        project_id=U.format(3),
        image_ref=DIGEST,
        command=("pytest", "-q", "$(rm -rf /)"),
        working_dir="",
        environment={"CI": "1"},
        wall_clock_seconds=60,
        cpu_millicores=500,
        memory_mib=256,
        max_processes=32,
        disk_mib=64,
        tmp_mib=32,
        max_output_bytes=1024 * 1024,
        max_log_bytes=4096,
        input_tar=b"",
    )
    values.update(overrides)
    return PreparedJob(**values)


# ── Contract ────────────────────────────────────────────────────────────────


def test_v11_spec_is_valid_and_v10_documents_still_validate():
    spec = _spec()
    assert spec.schema_version == "1.1" and spec.network.mode == "none" and spec.security.host_mounts is False
    v10 = _spec(schema_version="1.0", workspace=None, runtime_profile=None, purpose=None)
    assert v10.schema_version == "1.0"


@pytest.mark.parametrize(
    "overrides",
    [
        {"workspace": None},
        {"runtime_profile": None},
        {"purpose": "exfiltrate"},
        {"image": {"reference": "python:3.12"}},
        {"environment": {"GITHUB_TOKEN": "x"}},
        {"working_dir": "../etc"},
        {"limits": {"wall_clock_seconds": 60}},
        {"security": {"host_mounts": True}},
        {"network": {"mode": "none", "egress_allowlist": ["x.com:443"]}},
        {"unknown_field": 1},
        {"outputs": [{"path": "../../x", "name": "x", "media_type": "a/b", "max_bytes": 1}]},
    ],
)
def test_unsafe_or_incomplete_specs_are_rejected(overrides):
    with pytest.raises(ValidationError):
        _spec(**overrides)


# ── Fail-closed configuration ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "env,message",
    [
        ({"ENVIRONMENT": "production", "SANDBOX_BACKEND": "fake"}, "fake"),
        ({"ENVIRONMENT": "production", "SANDBOX_BACKEND": "docker", "SANDBOX_ISOLATION": "standard"}, "hardened"),
        ({"SANDBOX_ISOLATION": "hardened", "SANDBOX_OCI_RUNTIME": "runc"}, "runsc"),
        ({"SANDBOX_IMAGES": '{"py": "python:3.12"}'}, "digest"),
        ({"SANDBOX_BACKEND": "unrestricted-docker"}, "SANDBOX_BACKEND"),
    ],
)
def test_unsafe_configurations_are_refused(monkeypatch, env, message):
    monkeypatch.setenv("LLM_BUDGET_POLICY", "enforce")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    config_module.get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match=message):
            config_module.get_settings()
    finally:
        monkeypatch.undo()
        config_module.get_settings.cache_clear()


def test_sandbox_is_disabled_unless_configured(monkeypatch):
    monkeypatch.delenv("SANDBOX_BACKEND", raising=False)
    config_module.get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeUnavailable) as exc:
            sandbox.get_backend()
        assert exc.value.code == "SANDBOX_DISABLED"
    finally:
        config_module.get_settings.cache_clear()


def test_docker_backend_refuses_a_missing_runtime_profile():
    class FakeCli(DockerBackend):
        def _cli(self, args, *, timeout=60.0, stdin=None):
            import subprocess

            return subprocess.CompletedProcess(
                args, 0, b'{"Runtimes": {"runc": {}}, "SecurityOptions": ["name=seccomp,profile=builtin"]}', b""
            )

    with pytest.raises(RuntimeUnavailable) as exc:
        FakeCli(runtime="runsc", profile="hardened").verify()
    assert exc.value.code == "RUNTIME_PROFILE_UNAVAILABLE"
    with pytest.raises(RuntimeUnavailable):
        DockerBackend(runtime="runc", profile="hardened")
    FakeCli(runtime="runc", profile="standard").verify()  # runc + seccomp is accepted for the standard profile


# ── Docker argument hardening (pure) ────────────────────────────────────────


def test_cpu_limit_is_capped_at_the_hosts_cpu_count():
    backend = DockerBackend(runtime="runsc", profile="hardened")
    job = _prepared()
    assert backend.cpu_limit(job) == 0.5  # unknown host: the requested limit
    backend.host_cpus = 2
    big = _prepared(cpu_millicores=4000)
    assert backend.cpu_limit(big) == 2.0 and "--cpus 2.000" in " ".join(backend.run_args(big))
    assert backend.cpu_limit(job) == 0.5  # below the host count: unchanged


def test_job_container_arguments_enforce_the_isolation_profile():
    args = DockerBackend(runtime="runsc", profile="hardened").run_args(_prepared())
    joined = " ".join(args)
    for flag in (
        "--runtime runsc",
        "--network none",
        "--read-only",
        "--cap-drop ALL",
        "--security-opt no-new-privileges=true",
        "--user 65534:65534",
        "--pids-limit 32",
        "--memory 256m",
        "--memory-swap 256m",
        "--cpus 0.500",
        "--ipc private",
        "--log-driver none",
        "--pull never",
    ):
        assert flag in joined, flag
    assert "type=bind" not in joined and "docker.sock" not in joined and " -v " not in f" {joined} "
    assert "--privileged" not in args and "--network host" not in joined
    mounts = [args[i + 1] for i, a in enumerate(args) if a == "--mount"]
    assert mounts == [f"type=volume,src=bs-in-{U.format(1)},dst=/workspace/src,readonly"]
    envs = [args[i + 1] for i, a in enumerate(args) if a == "--env"]
    assert all("=" in e for e in envs)  # explicit values only: nothing is inherited from the host
    assert {e.split("=")[0] for e in envs} == {"CI", "HOME", "LANG", "BS_LOG_BYTES", "BS_WORKDIR"}
    # The user's command follows the fixed bootstrap as separate arguments (never interpolated into the script).
    i = args.index(BOOTSTRAP)
    assert args[i - 1] == "-c" and args[i + 1 :] == ["bs-bootstrap", "pytest", "-q", "$(rm -rf /)"]
    assert "$(rm" not in BOOTSTRAP and '"$@"' in BOOTSTRAP


def test_populate_container_has_no_network_or_capabilities():
    args = " ".join(DockerBackend(runtime="runsc", profile="hardened").populate_args(_prepared()))
    assert "--network none" in args and "--cap-drop ALL" in args and "type=bind" not in args


def test_the_docker_client_gets_a_minimal_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "super-secret")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/x")
    env = _client_env()
    assert "GEMINI_API_KEY" not in env and "DATABASE_URL" not in env and "API_KEY" not in env


# ── Request policy ──────────────────────────────────────────────────────────


def _req(**overrides):
    values = dict(
        workspace_id="w", workspace_revision="b" * 64, image="python-3.12", command=("pytest", "-q"), purpose="test"
    )
    values.update(overrides)
    return sandbox.ExecutionRequest(**values)


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"image": "ubuntu"}, "IMAGE_NOT_ALLOWED"),
        ({"network": "allowlist"}, "NETWORK_POLICY_UNSUPPORTED"),
        ({"environment": (("AWS_SECRET_ACCESS_KEY", "x"),)}, "ENV_NOT_ALLOWED"),
        ({"environment": (("PATH", "/evil"),)}, "ENV_NOT_ALLOWED"),
        ({"command": ()}, "INVALID_COMMAND"),
    ],
)
def test_requests_are_validated(sandbox_env, overrides, code):
    with pytest.raises(sandbox.SandboxError) as exc:
        sandbox.validate_request(_req(**overrides))
    assert exc.value.code == code


def test_approval_policy(sandbox_env, db, project, user):
    snap = make_snapshot(db, project)
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    db.commit()
    assert sandbox.approval_reasons(db, _req(), ws) == ["initial_execution"]
    assert set(sandbox.approval_reasons(db, _req(command=("bash", "-c", "make")), ws)) == {
        "shell_command",
        "command_outside_templates",
        "initial_execution",
    }
    assert "dependency_installation" in sandbox.approval_reasons(db, _req(purpose="install"), ws)
    with pytest.raises(sandbox.SandboxError):
        sandbox.default_limits({"wall_clock_seconds": 999_999})
    with pytest.raises(sandbox.SandboxError):
        sandbox.default_limits({"gpu": 1})


# ── Workspaces ──────────────────────────────────────────────────────────────


def test_workspaces_copy_snapshots_and_track_revisions(sandbox_env, db, project, user):
    snap = make_snapshot(db, project)
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    r1 = ws.revision_sha256
    assert ws.file_count == 3 and ws.source_manifest_sha256 == snap.manifest_sha256
    workspaces.write_file(db, ws, "app/new.py", b"x = 1\n")
    r2 = ws.revision_sha256
    workspaces.delete_file(db, ws, "README.md")
    assert len({r1, r2, ws.revision_sha256}) == 3 and ws.file_count == 3
    assert workspaces.read_file(db, ws, "app/new.py") == b"x = 1\n"
    from src.project_intel.models import SnapshotFile

    assert db.query(SnapshotFile).filter_by(snapshot_id=snap.id).count() == 3  # the snapshot itself is untouched
    tar = workspaces.materialize(db, ws).tar
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        members = tf.getmembers()
    assert all(m.isfile() for m in members) and {m.name for m in members} == {
        "app/main.py",
        "app/new.py",
        "tests/test_app.py",
    }


@pytest.mark.parametrize("path", ["../escape.py", "/etc/passwd", "a/../../x", "a\\b", "C:/x", "a/\x00b"])
def test_workspace_paths_are_validated(sandbox_env, db, project, user, path):
    snap = make_snapshot(db, project)
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    with pytest.raises(workspaces.WorkspaceError) as exc:
        workspaces.write_file(db, ws, path, b"x")
    assert exc.value.code == "UNSAFE_PATH"


def test_materialization_refuses_tampered_content(sandbox_env, db, project, user):
    from pathlib import Path

    from src.config import get_settings
    from src.platform.workspace import project_root

    snap = make_snapshot(db, project)
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    row = workspaces.files_of(db, ws)[0]
    blob = (
        project_root(Path(get_settings().workspace_root), project.organization_id, project.id)
        / f"repository-blobs/{row.sha256[:2]}/{row.sha256}"
    )
    blob.write_bytes(b"tampered")
    with pytest.raises(workspaces.WorkspaceError) as exc:
        workspaces.materialize(db, ws)
    assert exc.value.code == "SNAPSHOT_INTEGRITY_FAILED"


def test_workspace_size_limits(sandbox_env, db, project, user):
    sandbox_env(PI_MAX_FILES=3)
    snap = make_snapshot(db, project)
    ws = workspaces.create_from_snapshot(
        db, organization_id=project.organization_id, project_id=project.id, snapshot_id=snap.id, actor_id=user.id
    )
    with pytest.raises(workspaces.WorkspaceError) as exc:
        workspaces.write_file(db, ws, "one/more.py", b"x")
    assert exc.value.code == "TOO_MANY_FILES"
    with pytest.raises(workspaces.WorkspaceError) as exc:
        workspaces.write_file(db, ws, "app/main.py", b"x" * (workspaces.MAX_WRITE_BYTES + 1))
    assert exc.value.code == "FILE_TOO_LARGE"


# ── Result collection ───────────────────────────────────────────────────────


def _run_fake(*command, outputs=()):
    job = _prepared(command=command, input_tar=_input_tar({"app/main.py": b"print(1)\n"}))
    result = FakeBackend().run(job, lambda: False)
    spec = _spec(
        outputs=list(outputs),
        limits={
            "wall_clock_seconds": 60,
            "cpu_millicores": 500,
            "memory_mib": 256,
            "max_processes": 32,
            "disk_mib": 64,
            "max_output_bytes": 1024 * 1024,
        },
    )
    return result, spec


def _input_tar(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for p, c in files.items():
            info = tarfile.TarInfo(p)
            info.size = len(c)
            tf.addfile(info, io.BytesIO(c))
    return buf.getvalue()


def test_only_declared_outputs_are_collected(sandbox_env):
    result, spec = _run_fake(
        "bs-fake",
        "copy",
        "app/main.py",
        "report/main.txt",
        outputs=[{"path": "report", "name": "report", "media_type": "text/plain", "max_bytes": 100}],
    )
    collected = sandbox.parse_result(result.result_tar, spec)
    assert [(p, d) for p, d, _ in collected.outputs] == [("report/main.txt", b"print(1)\n")]
    result, spec = _run_fake("bs-fake", "write", "secret.txt", "x")
    assert sandbox.parse_result(result.result_tar, spec).dropped == ["secret.txt"]  # undeclared: dropped


@pytest.mark.parametrize("verb", ["evil-symlink", "evil-traversal", "evil-device"])
def test_unsafe_outputs_are_rejected(sandbox_env, verb):
    result, spec = _run_fake("bs-fake", verb)
    with pytest.raises(sandbox.SandboxError) as exc:
        sandbox.parse_result(result.result_tar, spec)
    assert exc.value.code.startswith("UNSAFE_OUTPUT_")


def test_logs_are_bounded_and_marked(sandbox_env):
    result, spec = _run_fake("bs-fake", "big-stdout", "10000")
    collected = sandbox.parse_result(result.result_tar, spec)
    assert len(collected.stdout) == 4096 and collected.stdout_bytes == 10000


def test_no_shell_true_anywhere_in_src():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "src"
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg == "shell":
                assert isinstance(node.value, ast.Constant) and node.value.value is False, path
