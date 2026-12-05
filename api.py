"""
BuildSphere API entry point.

Surfaces:
- /health and / (public);
- /platform/... (users, organizations, projects, plugins, job and legacy-run history);
- /v1/projects/{project_id}/intelligence/... (BuildSphere Intelligence);
- /v1/projects/{project_id}/runs, artifacts, usage and budgets (Boom, Phase 3).
The original LaunchPad AI endpoints are retired and answer 410 (ADR-010).
"""

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.boom.engine.api import router as boom_runs_router
from src.config import get_settings
from src.intelligence.api import register_intelligence_error_handlers
from src.intelligence.api import router as intelligence_router
from src.platform.artifacts.api import router as artifacts_router
from src.platform.api.error_handlers import register_exception_handlers
from src.platform.api.limits import MaxBodySizeMiddleware
from src.platform.api.retired import legacy_ai_router
from src.platform.api.router import platform_router
from src.platform.usage.api import router as usage_router
from src.workflows.agents_api import router as agents_router
from src.workflows.api import router as workflows_router
from src.workflows.project_intel_api import router as project_intel_router
from src.workflows.quality_api import router as quality_router
from src.workflows.recovery_api import router as recovery_router
from src.workflows.delivery_api import router as delivery_router
from src.workflows.sandbox_api import router as sandbox_router
from src.workflows.agents import build_agent_registry
from src.workflows.definitions import build_registry

settings = get_settings()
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

# Handlers and workflows the run API and brief/planning endpoints resolve against.
app.state.agent_registry = build_agent_registry()
app.state.boom_registry = build_registry(agent_registry=app.state.agent_registry)

register_exception_handlers(app)
register_intelligence_error_handlers(app)
app.include_router(platform_router)
app.include_router(intelligence_router)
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
