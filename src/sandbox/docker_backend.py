"""
OCI sandbox backend driving the Docker Engine (Phase 6, ADR-015).

This module is the ONLY place in BuildSphere that starts processes, and the
only process it starts is the `docker` CLI, with argument arrays (never a
shell) and a minimal client environment. Project code runs only inside the
container it creates.

Isolation profiles:
- hardened (required in production): `--runtime runsc` (gVisor). Project
  syscalls are served by gVisor's user-space kernel instead of the host
  kernel, which removes most of the host-kernel attack surface.
- standard (non-production, explicit opt-in): runc with every hardening flag
  below. It shares the host kernel: weaker than gVisor or a microVM.

Every job container gets:
  --runtime <pinned runtime> --network none --read-only --cap-drop ALL
  --security-opt no-new-privileges=true --user 65534:65534 --ipc private
  --pids-limit, --memory = --memory-swap, --cpus, --ulimit nofile/core
  tmpfs (size-limited) for /workspace/work, /workspace/out and /tmp
  the input as a docker-managed volume mounted read-only (no host bind mounts)
  --log-driver none, --pull never (images are curated and pre-pulled by digest)
  only allowlisted environment variables, passed explicitly (nothing inherited)
Timeouts and cancellation run `docker kill`, which terminates the whole
container (every descendant process in its PID namespace).
"""

import json
import os
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from .runtime import BOOTSTRAP, ManagedResource, PreparedJob, RunResult, RuntimeUnavailable

LABEL = "buildsphere.sandbox"
_CLIENT_ENV = (
    "PATH",
    "SYSTEMROOT",
    "SystemRoot",
    "WINDIR",
    "DOCKER_HOST",
    "DOCKER_CONTEXT",
    "DOCKER_CONFIG",
    "DOCKER_CERT_PATH",
    "DOCKER_TLS_VERIFY",
    "HOME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "TEMP",
    "TMP",
    "XDG_RUNTIME_DIR",
)


def _client_env() -> dict[str, str]:
    """Only what the docker CLI needs to reach the daemon. The container never sees any of it."""
    return {k: v for k, v in os.environ.items() if k in _CLIENT_ENV}


class DockerBackend:
    name = "docker"

    def __init__(
        self,
        *,
        binary: str = "docker",
        runtime: str = "runsc",
        profile: str = "hardened",
        sleep: Callable[[float], None] = time.sleep,
    ):
        if profile == "hardened" and runtime != "runsc":
            raise RuntimeUnavailable("PROFILE_MISMATCH", "The hardened profile requires the gVisor runsc runtime.")
        self.binary, self.runtime, self.profile, self.sleep = binary, runtime, profile, sleep
        self._verified = False
        self.host_cpus: int | None = None  # the daemon's CPU count, learned in verify()

    # ── CLI plumbing ────────────────────────────────────────────────────────

    def _cli(
        self, args: list[str], *, timeout: float = 60.0, stdin: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            return subprocess.run(
                [self.binary, *args],
                input=stdin,
                capture_output=True,
                timeout=timeout,
                env=_client_env(),
                check=False,
                shell=False,
            )
        except FileNotFoundError:
            raise RuntimeUnavailable("RUNTIME_NOT_INSTALLED", "The container runtime CLI is not installed.") from None
        except subprocess.TimeoutExpired:
            raise RuntimeUnavailable("RUNTIME_UNRESPONSIVE", "The container runtime did not respond.") from None

    def version(self) -> str:
        out = self._cli(["version", "--format", "{{.Server.Version}}"]).stdout.decode().strip()
        return f"docker/{out or 'unknown'}+{self.runtime}"

    def verify(self) -> None:
        """Fail closed: the daemon must offer the pinned runtime, seccomp (runc) and cgroup limits."""
        result = self._cli(["info", "--format", "{{json .}}"], timeout=30)
        if result.returncode != 0:
            raise RuntimeUnavailable("RUNTIME_UNAVAILABLE", "The container runtime is not reachable.")
        try:
            info = json.loads(result.stdout)
        except ValueError:
            raise RuntimeUnavailable("RUNTIME_UNAVAILABLE", "Unexpected container runtime response.") from None
        if self.runtime not in (info.get("Runtimes") or {}):
            raise RuntimeUnavailable(
                "RUNTIME_PROFILE_UNAVAILABLE",
                f"The OCI runtime {self.runtime!r} required by the {self.profile} profile is "
                "not installed; sandbox execution is refused.",
            )
        security = " ".join(info.get("SecurityOptions") or [])
        if self.runtime == "runc" and "seccomp" not in security:
            raise RuntimeUnavailable("SECCOMP_UNAVAILABLE", "seccomp is not enabled; execution is refused.")
        if not info.get("MemoryLimit", True) or not info.get("PidsLimit", True):
            raise RuntimeUnavailable("LIMITS_UNAVAILABLE", "cgroup memory/pids limits are unavailable.")
        ncpu = info.get("NCPU")
        self.host_cpus = ncpu if isinstance(ncpu, int) and ncpu > 0 else None
        self._verified = True

    def cpu_limit(self, job: PreparedJob) -> float:
        """
        The CPU ceiling applied to the container: the job's limit, capped at the daemon's CPU count (Docker
        refuses --cpus above it). Capping never loosens isolation: a container cannot use more CPUs than exist.
        """
        requested = job.cpu_millicores / 1000
        return min(requested, float(self.host_cpus)) if self.host_cpus else requested

    # ── argument construction (pure; unit-tested) ───────────────────────────

    def _labels(self, job: PreparedJob) -> list[str]:
        return [
            "--label",
            f"{LABEL}=1",
            "--label",
            f"{LABEL}.job={job.job_id}",
            "--label",
            f"{LABEL}.project={job.project_id}",
            "--label",
            f"{LABEL}.org={job.organization_id}",
        ]

    def _hardening(self, job: PreparedJob, *, log_driver: str = "none") -> list[str]:
        return [
            "--runtime",
            self.runtime,
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges=true",
            "--ipc",
            "private",
            "--pids-limit",
            str(job.max_processes),
            "--memory",
            f"{job.memory_mib}m",
            "--memory-swap",
            f"{job.memory_mib}m",
            "--cpus",
            f"{self.cpu_limit(job):.3f}",
            "--ulimit",
            "nofile=1024:1024",
            "--ulimit",
            "core=0",
            "--log-driver",
            log_driver,
            "--pull",
            "never",
            "--hostname",
            "sandbox",
            "--no-healthcheck",
        ]

    def populate_args(self, job: PreparedJob) -> list[str]:
        """Writes the verified input tarball into the job's read-only input volume (no network, no caps)."""
        return [
            "run",
            "--rm",
            "-i",
            "--name",
            f"bs-pop-{job.job_id}",
            *self._labels(job),
            *self._hardening(job),
            "--user",
            "0:0",
            "--mount",
            f"type=volume,src=bs-in-{job.job_id},dst=/dst",
            "--entrypoint",
            "tar",
            job.image_ref,
            "-xf",
            "-",
            "-C",
            "/dst",
            "--no-same-owner",
            "--no-same-permissions",
        ]

    def run_args(self, job: PreparedJob) -> list[str]:
        env: list[str] = []
        for key, value in sorted(
            {
                **job.environment,
                "HOME": "/tmp",
                "LANG": "C.UTF-8",
                "BS_LOG_BYTES": str(job.max_log_bytes),
                "BS_WORKDIR": job.working_dir,
            }.items()
        ):
            env += ["--env", f"{key}={value}"]
        return [
            "run",
            "--name",
            f"bs-job-{job.job_id}",
            *self._labels(job),
            *self._hardening(job),
            "--init",  # a minimal init reaps orphans, so leftover processes cannot exhaust the pids limit
            "--user",
            "65534:65534",
            "--mount",
            f"type=volume,src=bs-in-{job.job_id},dst=/workspace/src,readonly",
            "--tmpfs",
            f"/workspace/work:rw,nosuid,nodev,size={job.disk_mib}m,mode=1777",
            "--tmpfs",
            f"/workspace/out:rw,nosuid,nodev,noexec,size={max(1, job.max_output_bytes // (1024 * 1024))}m,mode=1777",
            "--tmpfs",
            f"/tmp:rw,nosuid,nodev,size={job.tmp_mib}m,mode=1777",
            *env,
            "--workdir",
            "/workspace/work",
            "--entrypoint",
            "/bin/sh",
            job.image_ref,
            "-c",
            BOOTSTRAP,
            "bs-bootstrap",
            *job.command,
        ]

    # ── execution ───────────────────────────────────────────────────────────

    def _exists(self, job_id: str) -> bool:
        return bool(self.managed_resources(job_id=job_id))

    def run(self, job: PreparedJob, should_stop: Callable[[], bool]) -> RunResult:
        if not self._verified:
            self.verify()
        reconciled = False
        if self._exists(job.job_id):
            # A previous attempt's container may still exist (worker crash): stop and remove it, then verify,
            # before starting anything. Never run two copies of the same job.
            if not self.cleanup(job.job_id):
                return RunResult(
                    "failed",
                    failure_code="RECONCILE_FAILED",
                    failure_message="A previous attempt could not be removed; not starting another.",
                )
            reconciled = True
        created = self._cli(["volume", "create", *self._labels(job), f"bs-in-{job.job_id}"])
        if created.returncode != 0:
            return RunResult(
                "failed",
                failure_code="RUNTIME_ERROR",
                failure_message="Input volume creation failed.",
                reconciled_previous_attempt=reconciled,
            )
        populate = self._cli(self.populate_args(job), stdin=job.input_tar, timeout=300)
        if populate.returncode != 0:
            code = (
                "IMAGE_UNAVAILABLE"
                if b"No such image" in populate.stderr or b"pull" in populate.stderr
                else "INPUT_MATERIALIZATION_FAILED"
            )
            return RunResult(
                "failed",
                failure_code=code,
                failure_message="The input could not be materialized.",
                reconciled_previous_attempt=reconciled,
            )
        return self._run_container(job, should_stop, reconciled)

    def _run_container(self, job: PreparedJob, should_stop: Callable[[], bool], reconciled: bool) -> RunResult:
        started = datetime.now(UTC)
        cap = job.max_output_bytes + 2 * job.max_log_bytes + 1024 * 1024
        proc = subprocess.Popen(
            [self.binary, *self.run_args(job)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_client_env(),
            shell=False,
        )
        chunks: list[bytes] = []
        state = {"size": 0, "overflow": False}

        def reader() -> None:
            assert proc.stdout is not None
            while block := proc.stdout.read(65536):
                if state["size"] + len(block) > cap:
                    state["overflow"] = True
                    continue  # keep draining so the container can finish; discard
                chunks.append(block)
                state["size"] += len(block)

        thread = threading.Thread(target=reader, daemon=True)
        stderr_bytes = 0

        def drain_stderr() -> None:
            nonlocal stderr_bytes
            assert proc.stderr is not None
            while block := proc.stderr.read(65536):
                stderr_bytes += len(block)

        diagnostics = threading.Thread(target=drain_stderr, daemon=True)
        thread.start()
        diagnostics.start()
        deadline = time.monotonic() + job.wall_clock_seconds
        outcome: str | None = None
        while proc.poll() is None:
            if should_stop():
                outcome = "cancelled"
            elif time.monotonic() > deadline:
                outcome = "expired"
            if outcome:
                self._cli(["kill", f"bs-job-{job.job_id}"], timeout=30)  # kills every process in the container
                break
            self.sleep(0.2)
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        thread.join(timeout=30)
        diagnostics.join(timeout=5)
        completed = datetime.now(UTC)
        state_info = self._inspect_state(job.job_id)
        resources = {
            "limits": {
                "cpu_millicores": job.cpu_millicores,
                "cpu_applied": self.cpu_limit(job),
                "memory_mib": job.memory_mib,
                "max_processes": job.max_processes,
                "disk_mib": job.disk_mib,
                "tmp_mib": job.tmp_mib,
                "wall_clock_seconds": job.wall_clock_seconds,
            },
            "oom_killed": bool(state_info.get("OOMKilled")),
            "runtime": self.runtime,
            "collection": {
                "docker_exit_code": proc.returncode,
                "container_exit_code": state_info.get("ExitCode"),
                "stdout_bytes": state["size"],
                "stderr_bytes": stderr_bytes,
                "streams_drained": not thread.is_alive() and not diagnostics.is_alive(),
            },
            "usage": "per-process accounting is not collected; limits are enforced by the runtime",
        }
        base: dict[str, Any] = {
            "started_at": started,
            "completed_at": completed,
            "resources": resources,
            "reconciled_previous_attempt": reconciled,
        }
        if outcome == "cancelled":
            return RunResult(
                "cancelled", failure_code="CANCELLED", failure_message="Cancelled; container killed.", **base
            )
        if outcome == "expired":
            return RunResult(
                "expired",
                failure_code="DEADLINE_EXCEEDED",
                failure_message=f"Exceeded {job.wall_clock_seconds}s; container killed.",
                **base,
            )
        if state["overflow"]:
            return RunResult(
                "failed",
                failure_code="OUTPUT_LIMIT_EXCEEDED",
                failure_message="The result exceeded the output limit.",
                **base,
            )
        if proc.returncode != 0 or not chunks or thread.is_alive() or diagnostics.is_alive():
            code = "MEMORY_LIMIT_EXCEEDED" if resources["oom_killed"] else "SANDBOX_ERROR"
            return RunResult(
                "failed",
                exit_code=state_info.get("ExitCode"),
                failure_code=code,
                failure_message="The sandbox did not produce a result.",
                **base,
            )
        return RunResult("completed", result_tar=b"".join(chunks), **base)

    def _inspect_state(self, job_id: str) -> dict[str, Any]:
        result = self._cli(["inspect", "--format", "{{json .State}}", f"bs-job-{job_id}"], timeout=30)
        try:
            return json.loads(result.stdout) if result.returncode == 0 else {}
        except ValueError:
            return {}

    # ── cleanup and reconciliation ──────────────────────────────────────────

    def managed_resources(
        self, project_id: str | None = None, *, job_id: str | None = None, strict: bool = False
    ) -> list[ManagedResource]:
        label = (
            f"label={LABEL}.job={job_id}"
            if job_id
            else (f"label={LABEL}.project={project_id}" if project_id else f"label={LABEL}=1")
        )
        out: list[ManagedResource] = []
        ps = self._cli(
            [
                "ps",
                "-a",
                "--filter",
                label,
                "--format",
                '{{.Names}}\t{{.Label "' + LABEL + '.job"}}\t{{.Label "' + LABEL + '.project"}}',
            ]
        )
        if strict and ps.returncode:
            raise RuntimeUnavailable("RUNTIME_INVENTORY", "Container inventory could not be verified.")
        for line in ps.stdout.decode().splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                out.append(ManagedResource("container", parts[0], parts[1], parts[2] or None))
        vols = self._cli(
            [
                "volume",
                "ls",
                "--filter",
                label,
                "--format",
                '{{.Name}}\t{{.Label "' + LABEL + '.job"}}\t{{.Label "' + LABEL + '.project"}}',
            ]
        )
        if strict and vols.returncode:
            raise RuntimeUnavailable("RUNTIME_INVENTORY", "Volume inventory could not be verified.")
        for line in vols.stdout.decode().splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                out.append(ManagedResource("volume", parts[0], parts[1], parts[2] or None))
        return out

    def cleanup(self, job_id: str) -> bool:
        for name in (f"bs-job-{job_id}", f"bs-pop-{job_id}"):
            self._cli(["rm", "-f", name], timeout=60)
        self._cli(["volume", "rm", "-f", f"bs-in-{job_id}"], timeout=60)
        return not self.managed_resources(job_id=job_id)

    def remove(self, resource: ManagedResource) -> None:
        if resource.kind == "container":
            self._cli(["rm", "-f", resource.name], timeout=60)
        else:
            self._cli(["volume", "rm", "-f", resource.name], timeout=60)
