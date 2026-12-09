"""Start a bounded review from an authorized immutable analysis."""

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine import service as engine
from src.boom.engine.api import RunRead, get_registry
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user
from src.project_intel.models import ProjectAnalysis

from .project_review import WORKFLOW, ReviewInput

router = APIRouter(prefix="/v1/projects/{project_id}", dependencies=[Depends(require_api_key)], tags=["project-review"])


@router.post("/review-runs", response_model=RunRead, status_code=202)
def start_review(
    payload: ReviewInput,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=255),
):
    analysis = db.get(ProjectAnalysis, str(payload.analysis_id))
    if analysis is None or analysis.project_id != project.id:
        raise HTTPException(404, "Analysis not found in this project.")
    if analysis.status != "ready":
        raise HTTPException(409, "Wait for the repository analysis to complete.")
    try:
        run, created = engine.create_run(
            db,
            registry,
            project_id=project.id,
            organization_id=project.organization_id,
            workflow_type=WORKFLOW,
            run_input=payload.model_dump(mode="json"),
            actor_id=user.id,
            idempotency_key=idempotency_key,
        )
    except engine.RunConflict as exc:
        return JSONResponse(status_code=409, content={"code": "idempotency_conflict", "detail": str(exc)})
    response.status_code = 202 if created else 200
    return RunRead.model_validate(run)
