"""
Retired endpoints (Phase 3, ADR-010).

The original LaunchPad generation pipeline and the synchronous AI job
endpoints are no longer part of BuildSphere. Their routes stay registered
so clients get an explicit, documented `410 Gone` (with the replacement,
where one exists) instead of a confusing 404 — and so nothing behind them
can execute legacy AI work. They never return success.
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

BRIEF_RUNS = "POST /v1/projects/{project_id}/intelligence/brief-runs"

# path -> replacement (None when the capability was removed outright)
RETIRED_LEGACY_AI_ROUTES: dict[str, str | None] = {
    "/parse-intent": BRIEF_RUNS,
    "/classify-tag": None,
    "/classify-tags": None,
    "/generate-project": None,
    "/heal-project": None,
    "/advise-business": BRIEF_RUNS,
}


def gone(what: str, replacement: str | None) -> JSONResponse:
    detail = f"{what} was retired in BuildSphere Phase 3."
    if replacement:
        detail += f" Use {replacement}."
    return JSONResponse(
        status_code=410, content={"detail": detail, "code": "endpoint_retired", "replacement": replacement}
    )


def legacy_ai_router() -> APIRouter:
    router = APIRouter(tags=["retired"], include_in_schema=False)
    for path, replacement in RETIRED_LEGACY_AI_ROUTES.items():

        def _handler(path: str = path, replacement: str | None = replacement) -> JSONResponse:
            return gone(f"POST {path}", replacement)

        router.add_api_route(path, _handler, methods=["POST"], name=f"retired{path.replace('/', '_')}")
    return router
