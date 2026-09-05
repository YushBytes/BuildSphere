import logging

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated, List, Optional

from src.config import get_settings
from src.auth import require_api_key
from src.security import PROJECT_SLUG_RE, safe_join

from src.intent_parser.parser        import parse_intent
from src.figma_classifier.classifier import classify_tag, classify_figma_file
from src.code_generator.generator    import generate_project
from src.self_healer.healer          import heal_project
from src.advisor.advisor             import advise

from src.platform.api.router import platform_router
from src.platform.api.error_handlers import register_exception_handlers

settings = get_settings()
logger   = logging.getLogger("launchpad.api")

app = FastAPI(
    title       = "LaunchPad AI - ML Service",
    description = "The ML brain of LaunchPad AI, plus the LaunchPad platform foundation (Phase 1).",
    version     = "1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(platform_router)


NonBlankDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=settings.max_description_length),
]
NonBlankTag = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=settings.max_tag_length),
]


class IntentRequest(BaseModel):
    description: NonBlankDescription


class TagRequest(BaseModel):
    tag: NonBlankTag


class TagsRequest(BaseModel):
    tags: List[NonBlankTag] = Field(..., min_length=1, max_length=settings.max_tags_count)


class GenerateRequest(BaseModel):
    description: NonBlankDescription
    tags: Optional[List[NonBlankTag]] = Field(default=[], max_length=settings.max_tags_count)


class HealRequest(BaseModel):
    # A directory name relative to the workspace root — never a filesystem path.
    project_dir: str = Field(..., pattern=PROJECT_SLUG_RE.pattern)


class AdviseRequest(BaseModel):
    description: NonBlankDescription


def _internal_error(action: str, exc: Exception) -> HTTPException:
    """Logs the real exception server-side and returns a safe, generic client error."""
    logger.exception("Unhandled error while %s", action)
    if isinstance(exc, ValueError):
        return HTTPException(status_code=502, detail=f"Upstream AI provider returned an invalid response while {action}.")
    return HTTPException(status_code=500, detail=f"Internal error while {action}.")


@app.get("/")
def root():
    return {"service": "LaunchPad AI - ML Service", "version": "1.0.0", "status": "running"}

@app.get("/health")
def health():
    return {
        "status": "healthy", "service": "LaunchPad ML",
        "modules": {
            "intent_parser": "online", "figma_classifier": "online",
            "code_generator": "online", "self_healer": "online",
            "business_advisor": "online",
        }
    }

@app.post("/parse-intent", dependencies=[Depends(require_api_key)])
def parse_intent_endpoint(request: IntentRequest):
    try:
        return {"success": True, "manifest": parse_intent(request.description)}
    except Exception as e:
        raise _internal_error("parsing intent", e)

@app.post("/classify-tag", dependencies=[Depends(require_api_key)])
def classify_tag_endpoint(request: TagRequest):
    try:
        return {"success": True, "result": classify_tag(request.tag)}
    except Exception as e:
        raise _internal_error("classifying tag", e)

@app.post("/classify-tags", dependencies=[Depends(require_api_key)])
def classify_tags_endpoint(request: TagsRequest):
    try:
        return {"success": True, "result": classify_figma_file(request.tags)}
    except Exception as e:
        raise _internal_error("classifying tags", e)

@app.post("/generate-project", dependencies=[Depends(require_api_key)])
def generate_project_endpoint(request: GenerateRequest):
    try:
        manifest    = parse_intent(request.description)
        tag_results = []
        if request.tags:
            tag_results = classify_figma_file(request.tags).get("components", [])
        summary = generate_project(manifest, tag_results)
        return {"success": True, "manifest": manifest, "summary": summary}
    except Exception as e:
        raise _internal_error("generating project", e)

@app.post("/heal-project", dependencies=[Depends(require_api_key)])
def heal_project_endpoint(request: HealRequest):
    try:
        project_path = safe_join(settings.workspace_root, request.project_dir)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project_dir.")

    if not project_path.exists():
        raise HTTPException(status_code=404, detail="Project not found.")

    try:
        return {"success": True, "report": heal_project(str(project_path))}
    except Exception as e:
        raise _internal_error("healing project", e)

@app.post("/advise-business", dependencies=[Depends(require_api_key)])
def advise_business_endpoint(request: AdviseRequest):
    try:
        manifest = parse_intent(request.description)
        return {"success": True, "manifest": manifest, "advice": advise(manifest)}
    except Exception as e:
        raise _internal_error("advising business", e)


if __name__ == "__main__":
    import os
    import uvicorn

    uvicorn.run(
        "api:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
        reload=not settings.is_production,
    )
