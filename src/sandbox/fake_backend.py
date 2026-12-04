"""
Deterministic fake sandbox backend (development and tests only; configuration
refuses SANDBOX_BACKEND=fake in production).

It NEVER executes anything. It reads the input tarball, interprets a tiny
command vocabulary and returns a result in exactly the real format, so the
collector, lifecycle, approvals and Boom integration are exercised without a
container runtime:

    bs-fake echo <text>            stdout
    bs-fake stderr <text>          stderr
    bs-fake exit <n>               exit status
    bs-fake write <out-path> <text>   create /workspace/out/<out-path>
    bs-fake copy <src-path> <out-path>  copy an input file to out/
    bs-fake sleep <seconds>        simulated duration (deadline -> expired)
    bs-fake big-stdout <bytes>     large stdout (truncated to the log limit)
    bs-fake oom                    simulated memory-limit kill
    bs-fake hang                   runs until cancelled or the deadline
    bs-fake evil-symlink | evil-traversal | evil-device    adversarial outputs
    <anything else>                exit 0, stdout "fake-ran: <argv>"

Runtime state is kept in a process-wide registry so tests can simulate
crashes, orphans and reconciliation.
"""

import io
import tarfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from .runtime import ManagedResource, PreparedJob, RunResult

Emulator = Callable[[list[str], dict[str, bytes]], tuple[bytes, bytes, int, dict[str, bytes]] | str | None]


class FakeRuntimeState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.resources: dict[str, ManagedResource] = {}
        self.runs: list[str] = []  # job ids, in start order
        self.running: set[str] = set()
        self.unavailable = False
        # Test-only emulators: (argv, input files) -> (stdout, stderr, exit, {out-path: bytes}) or None.
        # They script what a command "produced" without executing anything.
        self.emulators: list[Emulator] = []

    def reset(self) -> None:
        with self.lock:
            self.resources.clear()
            self.runs.clear()
            self.running.clear()
            self.unavailable = False
            self.emulators.clear()


STATE = FakeRuntimeState()


def _tar(members: list[tuple[tarfile.TarInfo, bytes | None]]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for info, data in members:
            tf.addfile(info, io.BytesIO(data) if data is not None else None)
    return buf.getvalue()


def _file(name: str, data: bytes) -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), 0o644
    return info, data


class FakeBackend:
    name = "fake"
    profile = "fake"

    def __init__(self, *, poll: float = 0.02, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self.poll, self.clock = poll, clock

    def version(self) -> str:
        return "fake/1"

    def verify(self) -> None:
        from .runtime import RuntimeUnavailable

        if STATE.unavailable:
            raise RuntimeUnavailable("RUNTIME_PROFILE_UNAVAILABLE", "The fake runtime is marked unavailable.")

    def run(self, job: PreparedJob, should_stop: Callable[[], bool]) -> RunResult:
        self.verify()
        reconciled = False
        with STATE.lock:
            if any(r.job_id == job.job_id for r in STATE.resources.values()):
                for key in [k for k, r in STATE.resources.items() if r.job_id == job.job_id]:
                    del STATE.resources[key]
                reconciled = True
            STATE.resources[f"bs-job-{job.job_id}"] = ManagedResource(
                "container", f"bs-job-{job.job_id}", job.job_id, job.project_id
            )
            STATE.resources[f"bs-in-{job.job_id}"] = ManagedResource(
                "volume", f"bs-in-{job.job_id}", job.job_id, job.project_id
            )
            STATE.runs.append(job.job_id)
            STATE.running.add(job.job_id)
        try:
            return self._run(job, should_stop, reconciled)
        finally:
            with STATE.lock:
                STATE.running.discard(job.job_id)

    def _run(self, job: PreparedJob, should_stop: Callable[[], bool], reconciled: bool) -> RunResult:
        started = self.clock()
        inputs: dict[str, bytes] = {}
        with tarfile.open(fileobj=io.BytesIO(job.input_tar)) as tf:
            for m in tf.getmembers():
                if m.isfile():
                    f = tf.extractfile(m)
                    inputs[m.name] = f.read() if f else b""
        argv = list(job.command)
        stdout, stderr, exit_code = b"", b"", 0
        outputs: list[tuple[tarfile.TarInfo, bytes | None]] = []
        base: dict[str, Any] = {
            "started_at": started,
            "reconciled_previous_attempt": reconciled,
            "resources": {
                "limits": {
                    "memory_mib": job.memory_mib,
                    "max_processes": job.max_processes,
                    "cpu_millicores": job.cpu_millicores,
                },
                "runtime": "fake",
            },
        }
        verb = argv[1] if argv[0] == "bs-fake" and len(argv) > 1 else None
        for emulate in list(STATE.emulators):
            scripted = emulate(argv, inputs)
            if isinstance(scripted, str):  # "hang" | "oom": simulate that runtime behaviour
                verb = scripted
                break
            if scripted is not None:
                stdout, stderr, exit_code, files = scripted
                outputs = [_file(f"out/{path}", data) for path, data in sorted(files.items())]
                verb = "emulated"
                break
        if verb == "hang":
            deadline = time.monotonic() + job.wall_clock_seconds
            while True:
                if should_stop():
                    return RunResult("cancelled", failure_code="CANCELLED", completed_at=self.clock(), **base)
                if time.monotonic() > deadline:
                    return RunResult("expired", failure_code="DEADLINE_EXCEEDED", completed_at=self.clock(), **base)
                time.sleep(self.poll)
        if verb == "sleep" and float(argv[2]) > job.wall_clock_seconds:
            return RunResult(
                "expired",
                failure_code="DEADLINE_EXCEEDED",
                completed_at=started + timedelta(seconds=job.wall_clock_seconds),
                **base,
            )
        if verb == "oom":
            return RunResult(
                "failed",
                exit_code=137,
                failure_code="MEMORY_LIMIT_EXCEEDED",
                completed_at=self.clock(),
                **{**base, "resources": {**base["resources"], "oom_killed": True}},
            )
        if verb == "echo":
            stdout = " ".join(argv[2:]).encode() + b"\n"
        elif verb == "stderr":
            stderr = " ".join(argv[2:]).encode() + b"\n"
        elif verb == "exit":
            exit_code = int(argv[2])
        elif verb == "write":
            outputs.append(_file(f"out/{argv[2]}", argv[3].encode()))
        elif verb == "copy":
            if argv[2] not in inputs:
                stderr, exit_code = f"no such file: {argv[2]}\n".encode(), 1
            else:
                outputs.append(_file(f"out/{argv[3]}", inputs[argv[2]]))
        elif verb == "big-stdout":
            stdout = b"x" * int(argv[2])
        elif verb == "evil-symlink":
            link = tarfile.TarInfo("out/link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            outputs.append((link, None))
        elif verb == "evil-traversal":
            outputs.append(_file("out/../../escape.txt", b"x"))
        elif verb == "evil-device":
            dev = tarfile.TarInfo("out/dev")
            dev.type = tarfile.CHRTYPE
            outputs.append((dev, None))
        elif verb is None:
            stdout = ("fake-ran: " + " ".join(argv)[:300]).encode() + b"\n"
        total_out = sum(len(d or b"") for _, d in outputs)
        if total_out > job.max_output_bytes:
            return RunResult("failed", failure_code="OUTPUT_LIMIT_EXCEEDED", completed_at=self.clock(), **base)
        result = _tar(
            [
                _file(".bs/stdout", stdout[: job.max_log_bytes]),
                _file(".bs/stderr", stderr[: job.max_log_bytes]),
                _file(".bs/stdout_bytes", f"{len(stdout)}\n".encode()),
                _file(".bs/stderr_bytes", f"{len(stderr)}\n".encode()),
                _file(".bs/exit", f"{exit_code}\n".encode()),
                *outputs,
            ]
        )
        return RunResult("completed", result_tar=result, completed_at=self.clock(), **base)

    def cleanup(self, job_id: str) -> bool:
        with STATE.lock:
            for key in [k for k, r in STATE.resources.items() if r.job_id == job_id]:
                del STATE.resources[key]
            return not any(r.job_id == job_id for r in STATE.resources.values())

    def managed_resources(self, project_id: str | None = None, *, job_id: str | None = None) -> list[ManagedResource]:
        with STATE.lock:
            return [
                r
                for r in STATE.resources.values()
                if (job_id is None or r.job_id == job_id) and (project_id is None or r.project_id == project_id)
            ]

    def remove(self, resource: ManagedResource) -> None:
        with STATE.lock:
            STATE.resources.pop(resource.name, None)
