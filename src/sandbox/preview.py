"""Private runsc preview adapter using the existing sandbox hardening profile."""

import base64
import json
import logging
import re
from collections.abc import Callable
from uuid import UUID

from src.config import get_settings
from src.quality.secrets import redact

from .docker_backend import DockerBackend
from .runtime import PreparedJob, RuntimeUnavailable

TTL_SECONDS = 900
MAX_RESPONSE = 512 * 1024
logger = logging.getLogger(__name__)
_BOOT = r"""
set -eu
while [ ! -f /input/.bs-ready ]; do sleep 1; done
cd /input
case "$1" in
  static)
    printf '%s\n' 'Serving verified static files'
    exec /usr/local/bin/python -I -m http.server 8080 --bind 127.0.0.1 --directory /input ;;
  python)
    printf '%s\n' 'Compiling Python source'
    /usr/local/bin/python -I -m compileall -q /input
    printf '%s\n' 'Starting application on private port 8080'
    exec /usr/local/bin/python -I -u -c '
import importlib.util, sys
from wsgiref.simple_server import make_server
sys.path.insert(0, "/input")
spec = importlib.util.spec_from_file_location("app", "/input/app.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with make_server("127.0.0.1", 8080, module.app) as server:
    server.serve_forever()
' ;;
  *) exit 64 ;;
esac
"""

# Invoked with a read-only interpreter and isolated imports. No host request
# headers, cookies, credentials or client destination enter the application.
_FETCH = """
import base64, http.client, json, sys
c = http.client.HTTPConnection("127.0.0.1", 8080, timeout=2)
c.request("GET", sys.argv[1], headers={"Connection": "close"})
r = c.getresponse()
body = r.read(524289)
if len(body) > 524288:
    sys.exit(65)
print(json.dumps([r.status, (r.getheader("Content-Type") or "").split(";", 1)[0][:100],
                  base64.b64encode(body).decode()]))
"""


class PreviewRuntime(DockerBackend):
    @classmethod
    def configured(cls) -> "PreviewRuntime":
        settings = get_settings()
        if settings.sandbox_backend != "docker" or settings.sandbox_isolation != "hardened":
            raise RuntimeUnavailable("PREVIEW_DISABLED", "Enable the hardened runsc sandbox to run a private preview.")
        return cls(binary=settings.sandbox_docker_binary)

    @staticmethod
    def name_for(run_id: str) -> str:
        return f"bs-preview-{UUID(run_id).hex}"

    def launch(self, job: PreparedJob, stack: str, progress: Callable[[str], bool]) -> None:
        self.verify()
        name = self.name_for(job.job_id)
        if not progress("materializing"):
            return
        result = self._cli(
            [
                "run",
                "--detach",
                "--rm",
                "--init",
                "--name",
                name,
                "--label",
                "buildsphere.preview=1",
                *self._hardening(job, log_driver="local"),
                "--log-opt",
                "max-size=64k",
                "--log-opt",
                "max-file=1",
                "--log-opt",
                "compress=false",
                "--user",
                "65534:65534",
                "--tmpfs",
                "/input:rw,nosuid,nodev,noexec,size=64m,mode=1777",
                "--tmpfs",
                "/tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777",
                "--env",
                "HOME=/tmp",
                "--env",
                "PORT=8080",
                "--env",
                "DATABASE_URL=sqlite:////tmp/preview.db",
                "--env",
                "BUILDSPHERE_SQLITE_PATH=/tmp/preview.db",
                "--entrypoint",
                "/usr/bin/timeout",
                job.image_ref,
                "-k",
                "5s",
                f"{TTL_SECONDS}s",
                "/bin/sh",
                "-c",
                _BOOT,
                "preview",
                stack,
            ],
            timeout=20,
        )
        if result.returncode:
            detail = redact(result.stderr[:800].decode("utf-8", errors="replace")).strip()
            logger.warning("Hardened preview container failed before source staging: %s", detail)
            raise RuntimeUnavailable("PREVIEW_CONTAINER", "The pinned image could not start under runsc.")
        if not progress("materializing"):
            self.remove_preview(job.job_id)
            return
        populated = self._cli(
            [
                "exec",
                "-i",
                name,
                "/bin/tar",
                "-xf",
                "-",
                "-C",
                "/input",
                "--no-same-owner",
                "--no-same-permissions",
            ],
            timeout=20,
            stdin=job.input_tar,
        )
        if populated.returncode:
            raise RuntimeUnavailable("PREVIEW_INPUT", "Verified snapshot files could not be staged.")
        if not progress("starting"):
            self.remove_preview(job.job_id)
            return
        if self._cli(["exec", name, "/usr/bin/touch", "/input/.bs-ready"], timeout=5).returncode:
            raise RuntimeUnavailable("PREVIEW_START", "The isolated application could not be started.")

    def fetch(self, run_id: str, path: str) -> tuple[int, str, bytes] | None:
        if not re.fullmatch(r"/[a-zA-Z0-9_./~-]{0,255}", path) or "//" in path or ".." in path.split("/"):
            return None
        result = self._cli(
            [
                "exec",
                self.name_for(run_id),
                "/usr/local/bin/python",
                "-I",
                "-c",
                _FETCH,
                path,
            ],
            timeout=5,
        )
        if result.returncode or len(result.stdout) > MAX_RESPONSE * 2:
            return None
        try:
            status, mime, data = json.loads(result.stdout)
            body = base64.b64decode(data, validate=True)
            if type(status) is int and 200 <= status <= 599 and len(body) <= MAX_RESPONSE:
                return status, mime, body
        except (ValueError, TypeError):
            pass
        return None

    def running(self, run_id: str) -> bool:
        result = self._cli(
            ["inspect", "--format", "{{.State.Running}} {{.HostConfig.Runtime}}", self.name_for(run_id)], timeout=5
        )
        return result.returncode == 0 and result.stdout.strip() == b"true runsc"

    def logs(self, run_id: str) -> str:
        result = self._cli(["logs", "--tail", "60", self.name_for(run_id)], timeout=5)
        if result.returncode:
            return ""
        return (result.stdout + result.stderr)[-8192:].decode("utf-8", errors="replace")

    def remove_preview(self, run_id: str) -> bool:
        name = self.name_for(run_id)
        self._cli(["rm", "-f", name], timeout=10)
        result = self._cli(["ps", "-aq", "--filter", f"name=^/{name}$"], timeout=5)
        return result.returncode == 0 and not result.stdout.strip()
