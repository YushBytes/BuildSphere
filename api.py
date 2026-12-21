"""
BuildSphere API entry point.

Surfaces:
- /health and / (public);
- /platform/... (users, organizations, projects, plugins, job and legacy-run history);
- /v1/projects/{project_id}/intelligence/... (BuildSphere Intelligence);
- /v1/projects/{project_id}/runs, artifacts, usage and budgets (Boom, Phase 3).
The original LaunchPad AI endpoints are retired and answer 410 (ADR-010).
"""

import hmac
import logging
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from src.bench.api import router as bench_router
from src.boom.engine.api import router as boom_runs_router
from src.config import get_settings
from src.intelligence.api import register_intelligence_error_handlers
from src.intelligence.api import router as intelligence_router
from src.workflows.copilot_api import router as copilot_router
from src.workflows.voice_api import router as voice_router
from src.workflows.preview_api import router as preview_router
from src.workflows.user_testing_api import router as user_testing_router
from src.workflows.backend_testing_api import router as backend_testing_router
from src.workflows.insights_api import router as insights_router
from src.intelligence.decisions import router as decisions_router
from src.workflows.project_review_api import router as project_review_router
from src.platform.artifacts.api import router as artifacts_router
from src.platform.api.error_handlers import register_exception_handlers
from src.platform.api.limits import MaxBodySizeMiddleware
from src.platform.api.retired import legacy_ai_router
from src.platform.api.router import platform_router
from src.platform.erasure_api import router as erasure_router
from src.platform.auth.api import router as auth_router
from src.platform.readiness_api import router as readiness_router
from src.platform.secrets.api import router as secrets_router
from src.platform.observability import RequestContextMiddleware, configure_logging, render_metrics
from src.platform.usage.api import router as usage_router
from src.workflows.agents_api import router as agents_router
from src.workflows.api import router as workflows_router
from src.workflows.project_intel_api import router as project_intel_router
from src.workflows.quality_api import router as quality_router
from src.workflows.recovery_api import router as recovery_router
from src.workflows.delivery_api import router as delivery_router
from src.workflows.sandbox_api import router as sandbox_router
from src.workflows.workspace_api import router as workspace_router
from src.workflows.acquisition_api import router as acquisition_router
from src.workflows.understanding_api import router as understanding_router
from src.workflows.xray_api import router as xray_router
from src.workflows.explorer_api import router as explorer_router
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import build_registry

settings = get_settings()
configure_logging(settings.log_format)
logger = logging.getLogger("buildsphere.api")

app = FastAPI(
    title="BuildSphere API",
    description="BuildSphere: platform foundation, BuildSphere Intelligence and Boom orchestration.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    MaxBodySizeMiddleware,
    max_bytes=settings.max_request_bytes,
    # Repository archive uploads (Phase 5) get their own, separately configured limit.
    overrides=[(r"/v1/projects/[^/]+/repository/imports/archive", settings.pi_max_archive_bytes)],
)
# Outermost: request id, IP/auth-route rate limits, access metrics and logs (Phase 12).
app.add_middleware(RequestContextMiddleware)

# Handlers and workflows the run API and brief/planning endpoints resolve against.
app.state.agent_registry = build_agent_registry()
app.state.boom_registry = build_registry(agent_registry=app.state.agent_registry)

register_exception_handlers(app)
register_intelligence_error_handlers(app)
app.include_router(auth_router)
app.include_router(platform_router)
app.include_router(erasure_router)
app.include_router(workspace_router)
app.include_router(acquisition_router)
app.include_router(understanding_router)
app.include_router(xray_router)
app.include_router(explorer_router)
app.include_router(secrets_router)
app.include_router(readiness_router)
app.include_router(bench_router)
app.include_router(intelligence_router)
app.include_router(copilot_router)
app.include_router(voice_router)
app.include_router(preview_router)
app.include_router(user_testing_router)
app.include_router(backend_testing_router)
app.include_router(insights_router)
app.include_router(decisions_router)
app.include_router(project_review_router)
app.include_router(boom_runs_router)
app.include_router(usage_router)
app.include_router(artifacts_router)
app.include_router(workflows_router)
app.include_router(agents_router)
app.include_router(project_intel_router)
app.include_router(sandbox_router)
app.include_router(quality_router)
app.include_router(recovery_router)
app.include_router(delivery_router)
app.include_router(legacy_ai_router())


@app.get("/")
def root():
    return {"service": "BuildSphere API", "version": "1.0.0", "status": "running"}


def _database_check() -> str:
    """'not_configured' | 'ok' | 'error' — a real round trip, not an assumption."""
    if not settings.database_url:
        return "not_configured"
    try:
        from sqlalchemy import text

        from src.platform.database import get_engine

        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        logger.exception("Health check: platform database unreachable")
        return "error"


def _migrations_check() -> str:
    """'ok' when the database schema is at the Alembic head this code expects, else 'behind' / 'error'."""
    if not settings.database_url:
        return "not_configured"
    try:
        from alembic.config import Config
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        from src.platform.database import get_engine

        heads = set(ScriptDirectory.from_config(Config(os.path.join(os.path.dirname(__file__), "alembic.ini"))).get_heads())
        with get_engine().connect() as conn:
            current = set(MigrationContext.configure(conn).get_current_heads())
        return "ok" if current == heads else "behind"
    except Exception:
        logger.exception("Readiness: migration state unavailable")
        return "error"


@app.get("/health/live")
def health_live():
    """Liveness: the process is serving requests. No dependency is checked (a restart would not fix one)."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """
    Readiness: the dependencies this instance needs to serve traffic. Reports states only, never connection
    strings, versions or configuration values. 503 while not ready.
    """
    checks = {"database": _database_check(), "migrations": _migrations_check()}
    if settings.auth_mode == "oidc":
        checks["authentication"] = "ok" if settings.oidc_issuer and settings.oidc_client_id else "not_configured"
    ready = all(v == "ok" for v in checks.values())
    return JSONResponse(status_code=200 if ready else 503, content={"status": "ready" if ready else "not_ready", "checks": checks})


def _metrics_allowed(request: Request) -> bool:
    auth = request.headers.get("authorization", "")
    if settings.metrics_token and auth.startswith("Bearer ") and hmac.compare_digest(auth[7:], settings.metrics_token):
        return True
    key = request.headers.get("x-api-key", "")
    return bool(settings.api_key and key and hmac.compare_digest(key, settings.api_key))


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    if not _metrics_allowed(request):
        return JSONResponse(status_code=401, content={"detail": "Missing or invalid metrics credentials."})
    from src.platform.database import get_session_factory

    db = get_session_factory()()
    try:
        return PlainTextResponse(render_metrics(db), media_type="text/plain; version=0.0.4")
    finally:
        db.close()


@app.get("/health")
def health():
    """
    Public liveness/readiness summary. Reports only what is actually
    checked: whether an LLM API key is configured (no provider call is
    made) and whether the platform database answers a query.
    """
    llm_configured = bool(settings.gemini_api_key)
    database = _database_check()
    degraded = (not llm_configured) or database == "error"
    return {
        "status": "degraded" if degraded else "healthy",
        "service": "BuildSphere API",
        "checks": {"llm_api_key_configured": llm_configured, "database": database},
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=not settings.is_production)
