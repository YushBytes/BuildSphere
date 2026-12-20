"""
Provider-neutral sandbox runtime interface (Phase 6, ADR-015).

A backend runs ONE prepared job in an isolated environment and returns a
bounded result. The control plane (src/sandbox/service.py, called from Boom
tasks) never executes project code itself: it hands an argument array, a
verified input tarball and limits to the backend.

Result format (shared by every backend, so collection is one code path):
a tar stream containing
    .bs/stdout  .bs/stderr      first N bytes of each stream
    .bs/stdout_bytes .bs/stderr_bytes   total bytes produced
    .bs/exit                    the command's exit status
    out/...                     files the command wrote under /workspace/out
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

# Fixed, BuildSphere-controlled bootstrap executed by /bin/sh INSIDE the sandbox. User input never enters this
# text: the command is passed as positional parameters and run as "$@" (no interpolation, no eval).
BOOTSTRAP = r"""
set -u
mkdir -p /workspace/out /tmp/.bs
cp -R /workspace/src/. /workspace/work/ 2>/tmp/.bs/copy_err || { echo "workspace copy failed" >&2; exit 97; }
# Start the supervisor before the workload. Collection must neither fork nor exec
# once the workload has used the last cgroup PID slot.
exec python3 -I -S -c '
import os
import signal
import subprocess
import sys
import tarfile

os.chdir("/workspace/work/" + os.environ["BS_WORKDIR"])
with open("/tmp/.bs/stdout.full", "wb") as stdout, open("/tmp/.bs/stderr.full", "wb") as stderr:
    result = subprocess.run(sys.argv[1:], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr)
try:
    os.kill(-1, signal.SIGKILL)
except ProcessLookupError:
    pass
os.chdir("/tmp/.bs")
with open("exit", "w", encoding="ascii") as status:
    status.write(str(result.returncode if result.returncode >= 0 else 128 - result.returncode) + "\n")
limit = int(os.environ["BS_LOG_BYTES"])
for stream in ("stdout", "stderr"):
    full = stream + ".full"
    with open(full, "rb") as source, open(stream, "wb") as target:
        size = os.fstat(source.fileno()).st_size
        remaining = limit
        while remaining > 0:
            block = source.read(min(remaining, 65536))
            if not block:
                break
            target.write(block)
            remaining -= len(block)
    with open(stream + "_bytes", "w", encoding="ascii") as count:
        count.write(str(size) + "\n")
    os.unlink(full)
os.unlink("copy_err")
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
    archive.add("/tmp/.bs", arcname=".bs")
    archive.add("/workspace/out", arcname="out")
' "$@"
""".strip()


class RuntimeUnavailable(Exception):
    """The configured runtime cannot provide the required isolation profile: execution is refused."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PreparedJob:
    job_id: str
    organization_id: str
    project_id: str
    image_ref: str
    command: tuple[str, ...]
    working_dir: str  # relative to the workspace copy; "" for the root
    environment: dict[str, str]
    wall_clock_seconds: int
    cpu_millicores: int
    memory_mib: int
    max_processes: int
    disk_mib: int
    tmp_mib: int
    max_output_bytes: int
    max_log_bytes: int
    input_tar: bytes


@dataclass
class RunResult:
    status: Literal["completed", "failed", "expired", "cancelled"]
    exit_code: int | None = None
    result_tar: bytes | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    resources: dict[str, Any] = field(default_factory=dict)
    reconciled_previous_attempt: bool = False


@dataclass(frozen=True)
class ManagedResource:
    kind: Literal["container", "volume"]
    name: str
    job_id: str
    project_id: str | None


class SandboxBackend(Protocol):
    name: str
    profile: str

    def version(self) -> str: ...

    def verify(self) -> None:
        """Raises RuntimeUnavailable unless the required isolation profile is available (fail closed)."""
        ...

    def run(self, job: PreparedJob, should_stop: Callable[[], bool]) -> RunResult: ...

    def cleanup(self, job_id: str) -> bool:
        """Removes every runtime resource of the job; True once none remain (verified)."""
        ...

    def managed_resources(self, project_id: str | None = None) -> list[ManagedResource]: ...

    def remove(self, resource: ManagedResource) -> None: ...
