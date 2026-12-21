"""Private runsc preview adapter using the existing sandbox hardening profile."""

import base64
import json
import logging
import re
import struct
import time
from collections.abc import Callable
from dataclasses import replace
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
  vite|express|flask|lab)
    /usr/local/bin/node /opt/buildsphere/browser.cjs &
    ;;
esac
case "$1" in
  lab)
    exec /usr/local/bin/python -I -m http.server 8080 --bind 127.0.0.1 --directory /input ;;
  vite)
    ln -s /opt/buildsphere/node_modules /input/node_modules
    /usr/local/bin/node /opt/buildsphere/node_modules/vite/bin/vite.js build --configLoader runner
    exec /usr/local/bin/python -I -m http.server 8080 --bind 127.0.0.1 --directory /input/dist ;;
  express)
    ln -s /opt/buildsphere/node_modules /input/node_modules
    exec /usr/local/bin/node --input-type=module -e '
import fs from "node:fs";
import {pathToFileURL} from "node:url";
const manifest = JSON.parse(fs.readFileSync("/input/package.json", "utf8"));
const entry = manifest.main || "index.js";
if (!["index.js", "server.js", "app.js"].includes(entry)) process.exit(64);
await import(pathToFileURL("/input/" + entry).href);
' ;;
  flask)
    exec /usr/local/bin/python -I -u -c '
import sys
from wsgiref.simple_server import make_server
sys.path.insert(0, "/input")
from app import app
with make_server("127.0.0.1", 8080, app) as server: server.serve_forever()
' ;;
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
options = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
c.request(options.get("method", "GET"), sys.argv[1], body=options.get("body", "").encode(),
          headers={"Connection": "close", "Content-Type": options.get("content_type", "application/json")})
r = c.getresponse()
body = r.read(524289)
if len(body) > 524288:
    sys.exit(65)
print(json.dumps([r.status, (r.getheader("Content-Type") or "").split(";", 1)[0][:100],
                  base64.b64encode(body).decode()]))
"""


class PreviewRuntime(DockerBackend):
    def comparison_environment(self, run_id: str) -> dict | None:
        """Read an allowlisted runtime receipt without retaining container configuration or environment values."""
        observed = self._cli(["inspect", self.name_for(run_id)], timeout=5)
        if observed.returncode:
            return None
        try:
            item = json.loads(observed.stdout)[0]
            host = item["HostConfig"]
            if host["Runtime"] != "runsc" or not item["State"]["Running"] or host["NetworkMode"] != "none":
                return None
            return {
                "image": item["Image"],
                **{
                    key: host[key]
                    for key in ("Runtime", "NetworkMode", "Memory", "NanoCpus", "PidsLimit", "ReadonlyRootfs")
                },
            }
        except (KeyError, TypeError, ValueError, IndexError):
            return None

    def image_for(self, stack: str) -> str:
        key = "preview-modern" if stack in {"vite", "express", "flask", "lab"} else "python-3.12"
        image = get_settings().sandbox_images.get(key)
        if not image:
            raise RuntimeUnavailable("PREVIEW_IMAGE", "The digest-pinned offline preview image is unavailable.")
        result = self._cli(["image", "inspect", image], timeout=5)
        if result.returncode:
            raise RuntimeUnavailable("PREVIEW_IMAGE", "The offline preview image must be provisioned before execution.")
        return image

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
        modern = stack in {"vite", "express", "flask", "lab"}
        if modern:
            job = replace(
                job, image_ref=self.image_for(stack), memory_mib=1024, max_processes=256, disk_mib=256, tmp_mib=256
            )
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
                *self._labels(job),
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
                f"/input:rw,nosuid,nodev,noexec,size={job.disk_mib}m,mode=1777",
                "--tmpfs",
                f"/tmp:rw,nosuid,nodev,noexec,size={job.tmp_mib}m,mode=1777",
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

    def fetch(
        self, run_id: str, path: str, *, method: str = "GET", body: str = "", content_type: str = "application/json"
    ) -> tuple[int, str, bytes] | None:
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
                json.dumps({"method": method, "body": body, "content_type": content_type}),
            ],
            timeout=5,
        )
        if result.returncode or len(result.stdout) > MAX_RESPONSE * 2:
            return None
        try:
            status, mime, data = json.loads(result.stdout)
            response_body = base64.b64decode(data, validate=True)
            if type(status) is int and 200 <= status <= 599 and len(response_body) <= MAX_RESPONSE:
                return status, mime, response_body
        except (ValueError, TypeError):
            pass
        return None

    def interact(self, run_id: str, command: dict) -> dict | None:
        started = time.monotonic()
        script = """
import http.client,json,sys
c=http.client.HTTPConnection('127.0.0.1',8081,timeout=10)
c.request('POST','/',body=sys.argv[1],headers={'Content-Type':'application/json'})
r=c.getresponse()
body=r.read(1500001)
if r.status != 200 or len(body)>1500000: sys.exit(65)
sys.stdout.buffer.write(body)
"""
        result = self._cli(
            ["exec", self.name_for(run_id), "/usr/local/bin/python", "-I", "-c", script, json.dumps(command)],
            timeout=13,
        )
        if result.returncode or len(result.stdout) > 1500000:
            return None
        try:
            data = json.loads(result.stdout)
            image = base64.b64decode(data["image"], validate=True)
            if not image.startswith(b"\x89PNG\r\n\x1a\n") or len(image) > 1048576:
                return None
            if (
                len(image) < 33
                or image[12:16] != b"IHDR"
                or struct.unpack(">II", image[16:24]) != (command["width"], 720)
            ):
                return None
            return {
                "image": base64.b64encode(image).decode(),
                "width": command["width"],
                "height": 720,
                "text": redact(str(data.get("text", ""))[:4096]),
                "latency_ms": round((time.monotonic() - started) * 1000),
            }
        except (KeyError, ValueError, TypeError):
            return None

    def testing_command(self, run_id: str, command: dict) -> dict | None:
        script = """
import http.client,json,sys
c=http.client.HTTPConnection('127.0.0.1',8082,timeout=25)
c.request('POST','/',body=sys.argv[1].encode(),headers={'Content-Type':'application/json'})
r=c.getresponse()
body=r.read(1600001)
if r.status != 200 or len(body)>1600000: sys.exit(65)
sys.stdout.buffer.write(body)
"""
        result = self._cli(
            [
                "exec",
                self.name_for(run_id),
                "/usr/local/bin/python",
                "-I",
                "-c",
                script,
                json.dumps(command, ensure_ascii=False),
            ],
            timeout=28,
        )
        if result.returncode or len(result.stdout) > 1600000:
            return None
        try:
            data = json.loads(result.stdout)
            if not isinstance(data, dict):
                return None
            return data
        except (ValueError, TypeError):
            return None

    def testing_http(self, run_id: str, path: str, request: dict) -> dict | None:
        if not re.fullmatch(r"/[A-Za-z0-9_./~?=&%+,-]{0,511}", path) or path.startswith("//"):
            return None
        script = """
import base64,http.client,json,sys,time
options=json.loads(sys.argv[2])
if options['method'] not in ['GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS']: sys.exit(65)
body=base64.b64decode(options.get('body',''),validate=True)
if len(body)>8192: sys.exit(65)
headers={'Connection':'close'}
forward=[('cookie','Cookie',2048),('content_type','Content-Type',128),
 ('user_agent','User-Agent',300),('authorization','Authorization',2048)]
for key,name,limit in forward:
 value=options.get(key,'')
 if len(value)>limit or '\\r' in value or '\\n' in value: sys.exit(65)
 if value: headers[name]=value
c=http.client.HTTPConnection('127.0.0.1',8080,timeout=3)
started=time.perf_counter()
c.request(options['method'],sys.argv[1],body=body,headers=headers)
r=c.getresponse()
data=r.read(524289)
if len(data)>524288: sys.exit(65)
allowed={'content-type','content-encoding','content-security-policy','x-content-type-options','location','set-cookie'}
result={key.lower():value for key,value in r.getheaders() if key.lower() in allowed and len(value)<=2048}
print(json.dumps({'status':r.status,'headers':result,'body':base64.b64encode(data).decode(),'http_duration_ms':round((time.perf_counter()-started)*1000,3)}))
"""
        result = self._cli(
            ["exec", self.name_for(run_id), "/usr/local/bin/python", "-I", "-c", script, path, json.dumps(request)],
            timeout=6,
        )
        if result.returncode or len(result.stdout) > 800000:
            return None
        try:
            value = json.loads(result.stdout)
            return value if isinstance(value, dict) else None
        except ValueError:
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
