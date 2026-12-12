"""Authorized Phase 6 projections; all model jobs use the shared explanation API."""

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project
from src.project_intel.foundation import scoped_analysis, source_evidence
from src.project_intel.models import GraphNode
from src.project_intel.source import SourceUnavailable
from src.project_intel.understanding import Understanding, build, selected_topic

from .project_intel_api import _error

router = APIRouter(
    prefix="/v1/projects/{project_id}/repository/snapshots/{version_id}/analyses/{analysis_id}",
    tags=["project-understanding"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/understanding", response_model=Understanding)
def understanding(
    version_id: str,
    analysis_id: str,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return build(db, project, scoped_analysis(db, project, version_id, analysis_id))
    except SourceUnavailable as error:
        return _error(error.status, error.code, error.detail)


def _check(db, project, version_id, analysis_id, topic_id):
    analysis = scoped_analysis(db, project, version_id, analysis_id)
    topic = selected_topic(build(db, project, analysis), topic_id)
    if not topic.evidence:
        raise SourceUnavailable(409, "check_unavailable", "This topic has no supported unambiguous source check.")
    evidence = source_evidence(db, project, analysis, topic.evidence[0].symbol_id, topic.evidence[0].line)
    choices = list(
        db.scalars(
            select(GraphNode)
            .where(
                GraphNode.analysis_id == analysis.id,
                GraphNode.kind == "file",
                GraphNode.path.is_not(None),
                GraphNode.path != evidence.path,
            )
            .order_by(GraphNode.path)
            .limit(3)
        )
    )
    options = [{"id": node.node_id, "label": node.path} for node in choices]
    options.append({"id": topic.evidence[0].symbol_id, "label": evidence.path})
    options.sort(key=lambda value: value["label"] or "")
    return topic, evidence, options


@router.get("/understanding/check")
def comprehension(
    version_id: str,
    analysis_id: str,
    response: Response,
    topic_id: str = Query(min_length=1, max_length=550),
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        topic, _, options = _check(db, project, version_id, analysis_id, topic_id)
    except SourceUnavailable as error:
        return _error(error.status, error.code, error.detail)
    return {
        "topic_id": topic.id,
        "question": f"Which file supplies the first source evidence for {topic.title}?",
        "options": options,
        "note": "Optional source-location practice; this does not measure mastery.",
    }


class CheckAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic_id: str = Field(min_length=1, max_length=550)
    answer: str = Field(pattern=r"^[a-f0-9]{24}$")


@router.post("/understanding/check")
def check_answer(
    version_id: str,
    analysis_id: str,
    payload: CheckAnswer,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        topic, evidence, options = _check(db, project, version_id, analysis_id, payload.topic_id)
    except SourceUnavailable as error:
        return _error(error.status, error.code, error.detail)
    if payload.answer not in {option["id"] for option in options}:
        return _error(422, "invalid_option", "Select an option from this source-version check.")
    return {
        "correct": payload.answer == topic.evidence[0].symbol_id,
        "feedback": f"The hash-verified source evidence is in {evidence.path}.",
        "evidence": evidence,
    }
