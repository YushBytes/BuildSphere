"""
Observability (Phase 12): request correlation, structured logs and metrics.

- Every request gets a request id (an inbound `X-Request-Id` is accepted only if it is a short safe token),
  echoed in the response and attached to every log record emitted while handling it. Workers bind run, task and
  domain identifiers the same way (`log_context`).
- `LOG_FORMAT=json` emits one JSON object per line with the correlation fields. Log records never include request
  bodies, headers, tokens or secret values; free text is truncated.
- Metrics use bounded labels only: HTTP method, route TEMPLATE (never the concrete path, so project ids and other
  user-controlled strings cannot create series), and status class. Domain metrics (queue depth, workflow, sandbox,
  quality, recovery, delivery and usage outcomes) are computed from the database at scrape time, so they are the
  same whichever worker answers. Request counters and latency histograms are per process (documented).
"""

import contextvars
import json
import logging
import re
import secrets
import threading
import time
from collections import defaultdict
from typing import Any

import anyio
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_CONTEXT: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar("bs_log_context", default=None)
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
CORRELATION_FIELDS = (
    "request_id",
    "user_id",
    "organization_id",
    "project_id",
    "run_id",
    "task_id",
    "execution_id",
    "job_id",
    "quality_run_id",
    "recovery_case_id",
    "delivery_case_id",
    "release_id",
    "deployment_id",
    "artifact_id",
    "approval_id",
    "bench_run_id",
)


class log_context:  # noqa: N801 — used as a context manager: `with log_context(run_id=...)`
    def __init__(self, **ids: Any):
        self.ids = {k: str(v) for k, v in ids.items() if v is not None and k in CORRELATION_FIELDS}

    def __enter__(self) -> "log_context":
        self.token = _CONTEXT.set({**(_CONTEXT.get() or {}), **self.ids})
        return self

    def __exit__(self, *exc: object) -> None:
        _CONTEXT.reset(self.token)


def bind(**ids: Any) -> None:
    """Adds identifiers to the current context (for the rest of the request or task)."""
    extra = {k: str(v) for k, v in ids.items() if v is not None and k in CORRELATION_FIELDS}
    _CONTEXT.set({**(_CONTEXT.get() or {}), **extra})


def current_context() -> dict[str, str]:
    return dict(_CONTEXT.get() or {})


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        doc: dict[str, Any] = {
            "ts": round(record.created, 3),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage()[:2000],
        }
        doc.update(_CONTEXT.get() or {})
        if record.exc_info and record.exc_info[0] is not None:
            doc["exception"] = record.exc_info[0].__name__  # type only: messages may carry data
        return json.dumps(doc, default=str)


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in (_CONTEXT.get() or {}).items():
            setattr(record, key, value)
        return True


def configure_logging(fmt: str) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_bs_configured", False) for h in root.handlers):
        return
    handler = logging.StreamHandler()
    handler._bs_configured = True  # type: ignore[attr-defined]
    handler.addFilter(ContextFilter())
    handler.setFormatter(
        JsonFormatter() if fmt == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    root.addHandler(handler)
    if root.level == logging.WARNING:
        root.setLevel(logging.INFO)


# ── metrics ──────────────────────────────────────────────────────────────────

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class _Registry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self.hist: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = {}

    def inc(self, name: str, labels: dict[str, str], value: float = 1.0) -> None:
        with self.lock:
            self.counters[(name, tuple(sorted(labels.items())))] += value

    def observe(self, name: str, labels: dict[str, str], seconds: float) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self.lock:
            h = self.hist.setdefault(key, [0.0] * (len(LATENCY_BUCKETS) + 2))  # buckets..., count, sum
            for i, bound in enumerate(LATENCY_BUCKETS):
                if seconds <= bound:
                    h[i] += 1
            h[-2] += 1
            h[-1] += seconds

    def render(self) -> list[str]:
        out: list[str] = []
        with self.lock:
            for (name, labels), value in sorted(self.counters.items()):
                out.append(f"{name}{_labels(dict(labels))} {value:g}")
            for (name, labels), h in sorted(self.hist.items()):
                base = dict(labels)
                for i, bound in enumerate(LATENCY_BUCKETS):
                    out.append(f"{name}_bucket{_labels({**base, 'le': f'{bound:g}'})} {h[i]:g}")
                out.append(f"{name}_bucket{_labels({**base, 'le': '+Inf'})} {h[-2]:g}")
                out.append(f"{name}_count{_labels(base)} {h[-2]:g}")
                out.append(f"{name}_sum{_labels(base)} {h[-1]:.6f}")
        return out


def _labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    body = ",".join(
        f'{k}="{str(v).replace(chr(92), "").replace(chr(34), "")[:120]}"' for k, v in sorted(labels.items())
    )
    return "{" + body + "}"


REGISTRY = _Registry()


def _route_template(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else "unmatched"


class RequestContextMiddleware:
    """Request id, IP and authentication-route rate limits, access metrics and an access log line."""

    def __init__(self, app: ASGIApp):
        self.app = app
        self.log = logging.getLogger("buildsphere.access")

    def _client(self, scope: Scope) -> str:
        from src.config import get_settings

        if get_settings().rate_limit_trust_forwarded:
            for name, value in scope.get("headers", []):
                if name == b"x-forwarded-for":
                    first = value.decode("latin-1").split(",")[0].strip()
                    if first and len(first) <= 64:
                        return first
        client = scope.get("client")
        return str(client[0]) if client else "unknown"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = next((v.decode("latin-1") for n, v in scope.get("headers", []) if n == b"x-request-id"), "")
        request_id = inbound if _SAFE_ID.match(inbound) else secrets.token_hex(8)
        token = _CONTEXT.set({"request_id": request_id})
        start = time.perf_counter()
        status_holder = {"status": 500}
        path = scope.get("path", "")

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            limited = await self._limit(scope, path)
            if limited is not None:
                status_holder["status"] = limited[0]
                await _send_json(send, limited[0], limited[1], request_id, limited[2])
                return
            await self.app(scope, receive, send_with_id)
        finally:
            elapsed = time.perf_counter() - start
            route = _route_template(scope)
            status_class = f"{status_holder['status'] // 100}xx"
            labels = {"method": scope.get("method", "GET"), "route": route, "status": status_class}
            REGISTRY.inc("buildsphere_http_requests_total", labels)
            REGISTRY.observe(
                "buildsphere_http_request_duration_seconds", {"method": labels["method"], "route": route}, elapsed
            )
            if path not in ("/health/live", "/metrics"):
                self.log.info("%s %s %s %.1fms", scope.get("method"), route, status_holder["status"], elapsed * 1000)
            _CONTEXT.reset(token)

    async def _limit(self, scope: Scope, path: str) -> tuple[int, dict[str, Any], int | None] | None:
        from src.config import get_settings
        from src.platform import ratelimit

        if not ratelimit.enabled() or path.startswith("/health"):
            return None
        settings = get_settings()
        client = self._client(scope)
        checks = [(f"ip:{client}", settings.rate_limit_ip_per_minute)]
        if path.startswith("/auth/"):
            checks.append((f"auth:{client}", settings.rate_limit_auth_per_minute))

        def run() -> None:
            from src.platform.database import get_session_factory

            ratelimit.hit_many(get_session_factory(), checks)

        try:
            await anyio.to_thread.run_sync(run)
        except ratelimit.RateLimited as exc:
            REGISTRY.inc("buildsphere_rate_limited_total", {"kind": exc.key_kind})
            return 429, {"code": "rate_limited", "detail": "Too many requests; retry later."}, exc.retry_after
        except ratelimit.LimiterUnavailable:
            return 503, {"code": "rate_limiter_unavailable", "detail": "Try again shortly."}, None
        return None


async def _send_json(send: Send, status: int, body: dict[str, Any], request_id: str, retry_after: int | None) -> None:
    headers = [(b"content-type", b"application/json"), (b"x-request-id", request_id.encode())]
    if retry_after is not None:
        headers.append((b"retry-after", str(retry_after).encode()))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": json.dumps(body).encode()})


def domain_metrics(db) -> list[str]:  # noqa: ANN001
    """Gauges computed from the database at scrape time (bounded labels: states and outcomes only)."""
    from sqlalchemy import func, select

    from src.boom.engine.models import Task, WorkflowRun
    from src.delivery.models import DeliveryCase, DeliveryDeployment
    from src.platform.usage.models import UsageLedgerEntry
    from src.quality.models import QualityRun
    from src.recovery.models import RecoveryCase
    from src.sandbox.models import SandboxJob

    out: list[str] = []

    def gauge(name: str, rows: Any, label: str) -> None:
        for value, count in rows:
            out.append(f"{name}{_labels({label: str(value)})} {int(count)}")

    gauge(
        "buildsphere_workflow_runs",
        db.execute(select(WorkflowRun.status, func.count()).group_by(WorkflowRun.status)),
        "status",
    )
    gauge("buildsphere_tasks", db.execute(select(Task.status, func.count()).group_by(Task.status)), "status")
    ready = db.execute(
        select(func.count()).select_from(Task).where(Task.status.in_(("ready", "retry_wait")))
    ).scalar_one()
    out.append(f"buildsphere_queue_depth {int(ready)}")
    attempts = db.execute(select(func.coalesce(func.sum(Task.attempt_count), 0))).scalar_one()
    out.append(f"buildsphere_task_attempts_total {int(attempts or 0)}")
    gauge(
        "buildsphere_sandbox_jobs",
        db.execute(select(SandboxJob.status, func.count()).group_by(SandboxJob.status)),
        "status",
    )
    gauge(
        "buildsphere_quality_runs",
        db.execute(
            select(func.coalesce(QualityRun.gate_outcome, "none"), func.count()).group_by(QualityRun.gate_outcome)
        ),
        "gate_outcome",
    )
    gauge(
        "buildsphere_recovery_cases",
        db.execute(select(RecoveryCase.state, func.count()).group_by(RecoveryCase.state)),
        "state",
    )
    gauge(
        "buildsphere_delivery_cases",
        db.execute(select(DeliveryCase.state, func.count()).group_by(DeliveryCase.state)),
        "state",
    )
    gauge(
        "buildsphere_deployments",
        db.execute(select(DeliveryDeployment.state, func.count()).group_by(DeliveryDeployment.state)),
        "state",
    )
    gauge(
        "buildsphere_llm_attempts",
        db.execute(
            select(func.coalesce(UsageLedgerEntry.outcome, "pending"), func.count()).group_by(UsageLedgerEntry.outcome)
        ),
        "outcome",
    )
    tokens = db.execute(
        select(
            func.coalesce(func.sum(UsageLedgerEntry.input_tokens), 0),
            func.coalesce(func.sum(UsageLedgerEntry.output_tokens), 0),
        )
    ).one()
    out.append(f'buildsphere_llm_tokens_total{{direction="input"}} {int(tokens[0])}')
    out.append(f'buildsphere_llm_tokens_total{{direction="output"}} {int(tokens[1])}')
    return out


def render_metrics(db) -> str:  # noqa: ANN001
    lines = ["# BuildSphere metrics (request series are per process; domain gauges are read from the database)"]
    lines += REGISTRY.render()
    try:
        lines += domain_metrics(db)
        lines.append("buildsphere_metrics_domain_up 1")
    except Exception:  # noqa: BLE001 — a scrape must not fail because one domain query failed
        logging.getLogger("buildsphere.metrics").exception("Domain metrics unavailable")
        lines.append("buildsphere_metrics_domain_up 0")
    return "\n".join(lines) + "\n"
