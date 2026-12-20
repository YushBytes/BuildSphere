"""
Security probes against a REAL container runtime (opt-in: BUILDSPHERE_SANDBOX_REAL=1).

Profile from BUILDSPHERE_SANDBOX_PROFILE: "standard" (runc + hardening; local development) or "hardened"
(gVisor runsc; CI installs it). Probes are safe: they observe the sandbox from inside and never attempt
destructive escapes. The image must be pre-pulled by digest (the backend never pulls).
"""

import io
import json
import os
import tarfile
import time
import uuid

import pytest

from src.config import DEFAULT_SANDBOX_IMAGES
from src.sandbox import service as sandbox
from src.sandbox.docker_backend import DockerBackend
from src.sandbox.runtime import PreparedJob

pytestmark = pytest.mark.skipif(
    os.environ.get("BUILDSPHERE_SANDBOX_REAL") != "1",
    reason="real-runtime probes are opt-in (BUILDSPHERE_SANDBOX_REAL=1)",
)
PROFILE = os.environ.get("BUILDSPHERE_SANDBOX_PROFILE", "standard")
IMAGE = DEFAULT_SANDBOX_IMAGES["python-3.12"]

PROBE = r"""
import json, os, socket, pathlib
r = {"uid": os.getuid(), "gid": os.getgid(), "env": sorted(os.environ), "hostname": socket.gethostname()}
status = open("/proc/self/status").read()
r["cap_eff"] = next(l.split()[1] for l in status.splitlines() if l.startswith("CapEff"))
r["no_new_privs"] = next((l.split()[1] for l in status.splitlines() if l.startswith("NoNewPrivs")), None)
def can_write(p):
    try:
        pathlib.Path(p).write_text("x"); return True
    except OSError:
        return False
r["write_root"] = can_write("/probe")
r["write_etc"] = can_write("/etc/probe")
r["write_src"] = can_write("/workspace/src/probe")
r["write_work"] = can_write("/workspace/work/probe")
r["write_out"] = can_write("/workspace/out/probe")
r["docker_sock"] = [p for p in ("/var/run/docker.sock", "/run/docker.sock", "/run/podman/podman.sock",
                                "/var/run/containerd/containerd.sock") if os.path.exists(p)]
r["net_ifaces"] = sorted(os.listdir("/sys/class/net")) if os.path.isdir("/sys/class/net") else []
def connect(host, port):
    s = socket.socket(); s.settimeout(2)
    try:
        s.connect((host, port)); return True
    except OSError:
        return False
    finally:
        s.close()
r["metadata"] = connect("169.254.169.254", 80)
r["internet"] = connect("1.1.1.1", 53)
try:
    socket.getaddrinfo("host.docker.internal", 80); r["host_dns"] = True
except OSError:
    r["host_dns"] = False
r["mounts"] = [l.split()[1] + " " + l.split()[2] for l in open("/proc/mounts").read().splitlines()]
r["home_entries"] = sorted(os.listdir("/home")) if os.path.isdir("/home") else []
r["cpu_max"] = open("/sys/fs/cgroup/cpu.max").read().strip() if os.path.exists("/sys/fs/cgroup/cpu.max") else None
print(json.dumps(r))
"""


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for p, c in files.items():
            info = tarfile.TarInfo(p)
            info.size, info.mode = len(c), 0o644
            tf.addfile(info, io.BytesIO(c))
    return buf.getvalue()


def _job(command, files=None, **limits) -> PreparedJob:
    values = dict(
        wall_clock_seconds=60,
        cpu_millicores=500,
        memory_mib=256,
        max_processes=64,
        disk_mib=32,
        max_output_bytes=1024 * 1024,
    )
    values.update(limits)
    return PreparedJob(
        job_id=str(uuid.uuid4()),
        organization_id="o",
        project_id="p",
        image_ref=IMAGE,
        command=tuple(command),
        working_dir="",
        environment={"CI": "1"},
        tmp_mib=32,
        max_log_bytes=256 * 1024,
        input_tar=_tar(files or {"probe.py": PROBE.encode()}),
        **values,
    )


@pytest.fixture(scope="module")
def backend():
    be = DockerBackend(runtime="runsc" if PROFILE == "hardened" else "runc", profile=PROFILE)
    be.verify()  # fail closed if the profile is unavailable
    return be


def _run(backend, job, should_stop=lambda: False):
    result = backend.run(job, should_stop)
    cleaned = backend.cleanup(job.job_id)
    assert cleaned and backend.managed_resources(job_id=job.job_id) == []
    return result


def _stdout(result) -> str:
    with tarfile.open(fileobj=io.BytesIO(result.result_tar)) as tf:
        return tf.extractfile(".bs/stdout").read().decode()


def _exit(result) -> int:
    with tarfile.open(fileobj=io.BytesIO(result.result_tar)) as tf:
        return int(tf.extractfile(".bs/exit").read().decode().strip())


def test_isolation_probe(backend, monkeypatch):
    monkeypatch.setenv("BS_HOST_CANARY", "leak-7f3a")
    result = _run(backend, _job(["python", "probe.py"]))
    assert result.status == "completed", result.failure_message
    r = json.loads(_stdout(result))
    assert (r["uid"], r["gid"]) == (65534, 65534)
    assert int(r["cap_eff"], 16) == 0, "all capabilities must be dropped"
    assert "BS_HOST_CANARY" not in r["env"] and not any(
        k.startswith(("GEMINI", "DATABASE", "API_KEY", "AWS")) for k in r["env"]
    )
    assert not r["write_root"] and not r["write_etc"] and not r["write_src"]  # read-only rootfs and input
    assert r["write_work"] and r["write_out"]
    assert r["docker_sock"] == []
    assert r["net_ifaces"] in ([], ["lo"]), r["net_ifaces"]
    assert not r["metadata"] and not r["internet"] and not r["host_dns"]
    host_markers = ("/Users", "/home/", "/mnt/", "C:", "/run/desktop", "/var/lib/docker")
    assert not any(any(m in mount.split()[0] for m in host_markers) for mount in r["mounts"]), r["mounts"]
    assert r["home_entries"] == []
    if r["cpu_max"]:
        quota, period = r["cpu_max"].split()
        assert quota != "max" and int(quota) / int(period) == pytest.approx(0.5, rel=0.05)


def test_deadline_kills_the_whole_process_tree(backend):
    code = b"import subprocess, time\nsubprocess.Popen(['sleep', '300'])\ntime.sleep(300)\n"
    started = time.monotonic()
    result = _run(backend, _job(["python", "slow.py"], {"slow.py": code}, wall_clock_seconds=3))
    assert result.status == "expired" and result.failure_code == "DEADLINE_EXCEEDED"
    assert time.monotonic() - started < 60  # killed, not waited out


def test_cancellation_kills_the_container(backend):
    stop_at = time.monotonic() + 2
    result = _run(backend, _job(["sleep", "300"], wall_clock_seconds=120), lambda: time.monotonic() > stop_at)
    assert result.status == "cancelled"


def test_pids_limit(backend):
    code = (
        b"import subprocess\nprocs = []\nok = 0\nerr = ''\n"
        b"for _ in range(300):\n    try:\n        procs.append(subprocess.Popen(['sleep', '30'])); ok += 1\n"
        b"    except OSError as e:\n        err = str(e); break\n"
        b"for p in procs:\n    p.kill(); p.wait()\nprint(ok, bool(err))\n"
    )
    # 64 leaves room for the runtime's own threads (gVisor's Sentry counts against the host pids cgroup).
    result = _run(backend, _job(["python", "fork.py"], {"fork.py": code}, max_processes=64))
    assert result.status == "completed" and result.result_tar, (result.status, result.failure_message)
    ok, failed = _stdout(result).split()
    assert int(ok) < 64 and failed == "True", (ok, failed)


def _stream(result, name: str) -> str:
    with tarfile.open(fileobj=io.BytesIO(result.result_tar)) as tf:
        return tf.extractfile(f".bs/{name}").read().decode(errors="replace")


@pytest.mark.parametrize("attempt", range(5))
def test_leftover_processes_do_not_block_collection(backend, attempt):
    """
    A job that exhausts the pids limit with background processes and exits without reaping them still
    finishes promptly with its results: the bootstrap kills leftovers and --init reaps them.
    """
    code = (
        b"import subprocess\nn = 0\ntry:\n    for _ in range(500):\n"
        b"        subprocess.Popen(['sleep', '300']); n += 1\nexcept OSError:\n    pass\n"
        b"print('spawned', n, flush=True)\n"
    )
    started = time.monotonic()
    result = _run(backend, _job(["python", "bg.py"], {"bg.py": code}, max_processes=64))
    assert result.status == "completed" and result.result_tar, (
        result.status,
        result.failure_code,
        result.exit_code,
        result.failure_message,
        result.resources,
    )
    out, err = _stream(result, "stdout"), _stream(result, "stderr")
    assert out.startswith("spawned "), (out, err[-2000:], _stream(result, "exit"))
    assert 0 < int(out.split()[1]) < 64, out
    assert _exit(result) == 0
    assert int(_stream(result, "stdout_bytes")) == len(out.encode())
    assert int(_stream(result, "stderr_bytes")) == len(err.encode())
    assert time.monotonic() - started < 60


def test_memory_limit(backend):
    code = b"x = bytearray(512 * 1024 * 1024)\nprint('allocated')\n"
    result = _run(backend, _job(["python", "mem.py"], {"mem.py": code}, memory_mib=128))
    if result.status == "completed":
        assert _exit(result) != 0 and "allocated" not in _stdout(result)
    else:
        assert result.failure_code in ("MEMORY_LIMIT_EXCEEDED", "SANDBOX_ERROR")


def test_disk_and_output_quotas(backend):
    code = (
        b"import os\ndef fill(p, n):\n    try:\n        with open(p, 'wb') as f:\n"
        b"            for _ in range(n):\n                f.write(os.urandom(1024 * 1024))\n        return 'ok'\n"
        b"    except OSError as e:\n        return 'ENOSPC' if e.errno == 28 else str(e.errno)\n"
        b"print(fill('/workspace/work/big', 64), fill('/workspace/out/big', 8))\n"
    )
    result = _run(
        backend, _job(["python", "fill.py"], {"fill.py": code}, disk_mib=16, max_output_bytes=2 * 1024 * 1024)
    )
    assert _stdout(result).split() == ["ENOSPC", "ENOSPC"]


def test_outputs_are_collected_through_the_safe_reader(backend):
    code = (
        b"import os\nos.makedirs('/workspace/out/r', exist_ok=True)\nopen('/workspace/out/r/a.txt', 'w').write('A')\n"
        b"os.symlink('/etc/passwd', '/workspace/out/link')\n"
    )
    result = _run(backend, _job(["python", "out.py"], {"out.py": code}))
    from src.boom.sandbox_contract import SandboxJobSpec

    spec = SandboxJobSpec.model_validate(
        {
            "schema_version": "1.1",
            "job_id": str(uuid.uuid4()),
            "organization_id": str(uuid.uuid4()),
            "project_id": str(uuid.uuid4()),
            "run_id": str(uuid.uuid4()),
            "task_id": str(uuid.uuid4()),
            "image": {"reference": IMAGE},
            "command": ["python", "out.py"],
            "limits": {
                "wall_clock_seconds": 60,
                "cpu_millicores": 500,
                "memory_mib": 256,
                "max_processes": 64,
                "disk_mib": 32,
                "max_output_bytes": 1024 * 1024,
            },
            "outputs": [{"path": "r", "name": "r", "media_type": "text/plain", "max_bytes": 100}],
            "workspace": {"workspace_id": str(uuid.uuid4()), "revision_sha256": "0" * 64},
            "runtime_profile": PROFILE,
            "purpose": "run",
        }
    )
    with pytest.raises(sandbox.SandboxError) as exc:  # the symlink in out/ makes the whole result untrusted
        sandbox.parse_result(result.result_tar, spec)
    assert exc.value.code == "UNSAFE_OUTPUT_UNSAFE_ENTRY"


def test_end_to_end_build_and_test_through_boom(client, db, project, user, sandbox_env):
    """API -> Boom -> real isolated container -> artifact registry, with a unittest run inside the sandbox."""
    import api as api_module
    from src.workflows.agents import build_agent_registry
    from src.workflows.definitions import build_registry
    from tests.workflow_support import run_until_settled

    from .conftest import auth, make_snapshot

    sandbox_env(
        SANDBOX_BACKEND="docker",
        SANDBOX_ISOLATION=PROFILE,
        SANDBOX_OCI_RUNTIME="runsc" if PROFILE == "hardened" else "runc",
    )
    original = api_module.app.state.boom_registry
    api_module.app.state.boom_registry = build_registry(agent_registry=build_agent_registry())
    try:
        snap = make_snapshot(
            db,
            project,
            {
                "calc.py": "def add(a, b):\n    return a + b\n",
                "test_calc.py": "import unittest\nfrom calc import add\n\n\nclass T(unittest.TestCase):\n"
                "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
                "build.py": "import compileall, pathlib\nassert compileall.compile_dir('.', quiet=1)\n"
                "pathlib.Path('/workspace/out/BUILD_OK').write_text('built')\n",
            },
        )
        base = f"/v1/projects/{project.id}/sandbox"
        ws = client.post(f"{base}/workspaces", json={"snapshot_id": snap.id}, headers=auth(user.id)).json()

        def execute(command, outputs=()):
            r = client.post(
                f"{base}/executions",
                headers=auth(user.id),
                json={
                    "workspace_id": ws["id"],
                    "workspace_revision": ws["revision_sha256"],
                    "image": "python-3.12",
                    "command": command,
                    "purpose": "build",
                    "outputs": list(outputs),
                    "limits": {"wall_clock_seconds": 120, "memory_mib": 256},
                },
            )
            assert r.status_code == 202, r.text
            job = r.json()
            if run_until_settled(api_module.app.state.boom_registry, job["run_id"]) == "waiting_approval":
                current = client.get(f"{base}/executions/{job['id']}", headers=auth(user.id)).json()
                client.post(
                    f"{base}/executions/{job['id']}/approval",
                    headers=auth(user.id),
                    json={"decision": "approved", "spec_sha256": current["spec_sha256"]},
                )
                run_until_settled(api_module.app.state.boom_registry, job["run_id"])
            return client.get(f"{base}/executions/{job['id']}", headers=auth(user.id)).json()

        built = execute(
            ["python", "build.py"],
            [{"path": "BUILD_OK", "name": "build", "media_type": "text/plain", "max_bytes": 100}],
        )
        assert (built["status"], built["exit_code"], built["cleanup_status"]) == ("completed", 0, "done"), built
        assert built["backend"].endswith("runsc" if PROFILE == "hardened" else "runc")
        tested = execute(["python", "-m", "unittest"])
        assert tested["status"] == "completed" and tested["requires_approval"] is False  # template after approval
        log = client.get(f"{base}/executions/{tested['id']}/logs?stream=stderr", headers=auth(user.id)).text
        assert "Ran 1 test" in log and "OK" in log
        art = next(
            a
            for a in client.get(f"{base}/executions/{built['id']}/artifacts", headers=auth(user.id)).json()["items"]
            if a["artifact_type"] == "sandbox_output"
        )
        content = client.get(f"/v1/projects/{project.id}/artifacts/{art['id']}/content", headers=auth(user.id))
        assert content.content == b"built" and content.headers["x-content-sha256"] == art["sha256"]
    finally:
        api_module.app.state.boom_registry = original
