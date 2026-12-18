"""Speech and trusted playback cues in the existing project Copilot boundary."""

import hashlib
import json
import re
import time
from dataclasses import asdict
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.auth import require_api_key
from src.boom.engine import Registry
from src.boom.engine.api import get_registry
from src.llm.speech import MAX_AUDIO_BYTES, InvalidAudio, SpeechBusy, SpeechUnavailable, speech_runtime
from src.llm.speech_cache import speech_cache
from src.platform.api.deps import get_authorized_project, get_db
from src.platform.models import Project, User
from src.platform.services.auth import get_current_user
from src.platform.services.authorization import require_project_access
from src.platform.services.errors import NotFoundError
from src.project_intel import explorer
from src.project_intel.foundation import scoped_analysis
from src.project_intel.models import Finding, GraphEdge, GraphNode, ProjectAnalysis
from src.project_intel.source import SourceUnavailable, read_source
from src.project_intel.understanding import build, retrieve_topic, selected_topic

from .local_explanation import ExplanationRequest
from .project_intel_api import _current_explanation, _find_explanation, submit_explanation

router = APIRouter(prefix="/v1/projects/{project_id}/copilot/guide", dependencies=[Depends(require_api_key)])
PRIVATE = {"Cache-Control": "private, no-store"}


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_id: UUID | None = None
    analysis_id: UUID | None = None
    node_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{24}$")
    path: str | None = Field(default=None, min_length=1, max_length=500)
    start_line: int | None = Field(default=None, ge=1, le=1000000)
    end_line: int | None = Field(default=None, ge=1, le=1000000)
    page: str = Field(default="overview", pattern=r"^[a-z-]{1,40}$")
    mode: Literal["product", "journey", "architecture"] = "architecture"
    relationship_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{24}$")
    topic_id: str | None = Field(default=None, min_length=1, max_length=550)
    step_id: str | None = Field(default=None, min_length=1, max_length=100)
    finding_id: str | None = Field(default=None, min_length=1, max_length=40)
    explanation_id: UUID | None = None

    @model_validator(mode="after")
    def range_pair(self):
        if self.step_id and not self.topic_id:
            raise ValueError("Select a topic for the walkthrough step.")
        if (self.start_line is None) != (self.end_line is None):
            raise ValueError("Supply both source range endpoints.")
        if self.start_line is not None and self.end_line is not None:
            if not 0 <= self.end_line - self.start_line < 80:
                raise ValueError("Select an ordered range of at most 80 lines.")
        return self


class GuideQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    selection: Selection
    question: str = Field(min_length=4, max_length=500)
    level: Literal["beginner", "developer", "advanced"] = "developer"
    conversation_ids: list[UUID] = Field(default_factory=list, max_length=3)
    regenerate: bool = False


def resolve_selection(db: Session, project: Project, selection: Selection, question: str = ""):
    if selection.analysis_id:
        analysis = db.get(ProjectAnalysis, str(selection.analysis_id))
        if analysis is None:
            raise NotFoundError("Guide source context unavailable.")
    else:
        stmt = select(ProjectAnalysis).where(
            ProjectAnalysis.project_id == project.id, ProjectAnalysis.status == "ready"
        )
        if selection.version_id:
            stmt = stmt.where(ProjectAnalysis.snapshot_id == str(selection.version_id))
        analysis = db.scalar(stmt.order_by(ProjectAnalysis.created_at.desc(), ProjectAnalysis.id).limit(1))
        if analysis is None:
            raise NotFoundError("Select an analysed repository version before starting the guide.")
    analysis = scoped_analysis(db, project, str(selection.version_id or analysis.snapshot_id), analysis.id)
    node = db.get(GraphNode, (analysis.id, selection.node_id)) if selection.node_id else None
    if selection.node_id and (node is None or (selection.path and node.path != selection.path)):
        raise NotFoundError("The guide entity is not in this file and analysis.")
    topic = None
    if selection.topic_id:
        topic = selected_topic(build(db, project, analysis), selection.topic_id)
        if selection.step_id and not any(step.id == selection.step_id for step in topic.steps):
            raise NotFoundError("The guide step is not in this source topic.")
        if node is None:
            proofs = retrieve_topic(db, project, analysis, topic, question)
            node = db.get(GraphNode, (analysis.id, proofs[0].symbol_id)) if proofs else None
    path = selection.path
    if selection.finding_id:
        finding = db.get(Finding, (analysis.id, selection.finding_id))
        if finding is None:
            raise NotFoundError("The selected static finding is unavailable.")
        reference = next((e for e in finding.evidence if isinstance(e, dict) and e.get("path")), None)
        if not reference or (path and path != reference["path"]) or (node and node.path != reference["path"]):
            raise NotFoundError("The selected finding does not match the current source.")
        path = reference["path"]
    if node is None and path:
        node = db.scalar(
            select(GraphNode)
            .where(GraphNode.analysis_id == analysis.id, GraphNode.path == path, GraphNode.kind.in_(["file", "module"]))
            .limit(1)
        )
        if node is None:
            raise NotFoundError("The source file is not available in this analysis.")
    # Discovery is a bounded stored-source lookup, not a model-invented target.
    discovery = question and any(term in question.lower() for term in ("where ", "find ", "authentication implemented"))
    if discovery and not selection.relationship_id and not selection.finding_id:
        matches = explorer.search(
            db,
            project,
            analysis,
            query=question[:160],
            mode="discovery",
            limit=5,
            prefix="",
            category="",
            language="",
            case_sensitive=False,
            cursor=0,
        )
        if matches["items"]:
            candidate = matches["items"][0]
            terms = matches.get("terms", [])[:20]
            discovered = (
                db.scalar(
                    select(GraphNode)
                    .where(
                        GraphNode.analysis_id == analysis.id,
                        GraphNode.path == candidate["path"],
                        GraphNode.kind.in_(["function", "endpoint", "class"]),
                        or_(*(GraphNode.name.icontains(term, autoescape=True) for term in terms)),
                    )
                    .order_by(GraphNode.line_start, GraphNode.node_id)
                    .limit(1)
                )
                if terms
                else None
            )
            if discovered is None:
                discovered = db.scalar(
                    select(GraphNode)
                    .where(
                        GraphNode.analysis_id == analysis.id,
                        GraphNode.path == candidate["path"],
                        GraphNode.kind.in_(["file", "module"]),
                    )
                    .order_by(GraphNode.node_id)
                    .limit(1)
                )
            if discovered is not None:
                node, topic = discovered, None
    if node is None and not path and not selection.node_id:
        view = build(db, project, analysis)
        topic = selected_topic(view, "overview")
        proofs = retrieve_topic(db, project, analysis, topic)
        if proofs:
            node = db.get(GraphNode, (analysis.id, proofs[0].symbol_id))
        else:
            topic = None
            candidates = db.scalars(
                select(GraphNode)
                .where(GraphNode.analysis_id == analysis.id, GraphNode.kind.in_(["file", "module"]))
                .order_by(GraphNode.path)
                .limit(40)
            )
            for candidate in candidates:
                try:
                    read_source(db, project, analysis.snapshot_id, candidate.path or "")
                    node = candidate
                    break
                except SourceUnavailable:
                    continue
    if node is None or not node.path:
        raise NotFoundError("No supported readable source is available for this guide context.")
    read_source(db, project, analysis.snapshot_id, node.path)
    if selection.relationship_id:
        edge = db.get(GraphEdge, (analysis.id, selection.relationship_id))
        if edge is None or node.node_id not in {edge.source_id, edge.target_id}:
            raise NotFoundError("The relationship does not belong to this source entity.")
    canonical = {
        **selection.model_dump(mode="json"),
        "project_id": project.id,
        "version_id": analysis.snapshot_id,
        "analysis_id": analysis.id,
        "node_id": node.node_id,
        "path": node.path,
        "node_name": node.name,
        "node_kind": node.kind,
        "topic_id": topic.id if topic else None,
    }
    if discovery and (node.node_id != selection.node_id or node.path != selection.path or selection.topic_id):
        canonical.update(start_line=None, end_line=None, step_id=None)
    return analysis, node, topic, canonical


@router.post("/context")
def context(
    selection: Selection,
    response: Response,
    project: Project = Depends(get_authorized_project),
    db: Session = Depends(get_db),
):
    try:
        _, _, _, canonical = resolve_selection(db, project, selection)
    except SourceUnavailable as error:
        raise HTTPException(error.status, error.detail) from None
    response.headers.update(PRIVATE)
    return {"selection": canonical, "speech": speech_runtime().capabilities()}


@router.post("/turns", status_code=202)
def ask(
    payload: GuideQuestion,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    registry: Registry = Depends(get_registry),
):
    try:
        analysis, node, topic, canonical = resolve_selection(db, project, payload.selection, payload.question)
    except SourceUnavailable as error:
        raise HTTPException(error.status, error.detail) from None
    if payload.selection.explanation_id:
        previous = _find_explanation(db, project, str(payload.selection.explanation_id))
        if (
            previous.created_by != user.id
            or (previous.input.get("version_id"), previous.input.get("analysis_id"))
            != (analysis.snapshot_id, analysis.id)
            or _current_explanation(db, project, previous).result is None
        ):
            raise NotFoundError("The current explanation is unavailable in this source context.")
    graph_direction = None
    if (
        not topic
        and not payload.selection.relationship_id
        and not payload.selection.finding_id
        and re.search(r"depend|caller|communicat|frontend.{0,40}backend|backend.{0,40}frontend", payload.question, re.I)
    ):
        graph_direction = (
            "in" if re.search(r"depend on (?:this|the selected)|dependents|caller", payload.question, re.I) else "both"
        )
    kind = (
        None
        if topic or payload.selection.relationship_id or graph_direction
        else {
            "file": "file",
            "module": "file",
            "function": "function",
            "endpoint": "function",
            "class": "class",
        }.get(node.kind)
    )
    start, end = canonical["start_line"], canonical["end_line"]
    if start is not None and not topic and not payload.selection.relationship_id and not graph_direction:
        kind = "selection"
    elif topic or payload.selection.relationship_id or graph_direction:
        start = end = None
    purpose = (
        "source"
        if topic is None
        else topic.category
        if topic.category in {"overview", "technology", "feature", "workflow", "lesson", "interview"}
        else "lesson"
    )
    request = ExplanationRequest(
        version_id=analysis.snapshot_id,
        analysis_id=analysis.id,
        symbol_id=node.node_id,
        question=payload.question,
        purpose=purpose,
        level=payload.level,
        topic_id=topic.id if topic else None,
        step_id=canonical["step_id"],
        code_kind=kind,
        source_start=start,
        source_end=end,
        relationship_id=payload.selection.relationship_id,
        guide_mode=True,
        conversation_ids=[str(value) for value in payload.conversation_ids],
        context_explanation_id=str(payload.selection.explanation_id) if payload.selection.explanation_id else None,
        regenerate=payload.regenerate,
        guide_page=payload.selection.page,
        guide_xray_mode=payload.selection.mode,
        guide_graph_direction=graph_direction,
        finding_id=payload.selection.finding_id,
    )
    result = submit_explanation(request, response, project, user, db, registry)
    response.headers.update(PRIVATE)
    return result


@router.post("/transcribe")
async def transcribe(request: Request, project: Project = Depends(get_authorized_project)):
    from starlette.concurrency import run_in_threadpool

    if request.headers.get("content-type", "").split(";")[0] not in {"audio/wav", "audio/x-wav"}:
        raise HTTPException(415, "Send the bounded PCM WAV recording produced by the guide.")
    data = bytearray()
    async for chunk in request.stream():
        if len(chunk) > MAX_AUDIO_BYTES - len(data):
            raise HTTPException(413, "The recording exceeds its audio budget.")
        data.extend(chunk)
    try:
        result = await run_in_threadpool(speech_runtime().transcribe, bytes(data))
    except InvalidAudio as error:
        raise HTTPException(422, str(error)) from None
    except SpeechUnavailable as error:
        raise HTTPException(503, str(error)) from None
    except SpeechBusy as error:
        raise HTTPException(429, str(error)) from None
    return Response(json.dumps(asdict(result)), media_type="application/json", headers=PRIVATE)


def checked_job(db: Session, project: Project, user: User, run_id: str):
    run = _find_explanation(db, project, run_id)
    if run.created_by != user.id or run.input.get("guide_mode") is not True:
        raise NotFoundError("Guide response not found in this account.")
    view = _current_explanation(db, project, run)
    if view.status != "completed" or view.result is None:
        raise HTTPException(409, "No completed, source-verified guide answer is available.")
    return run, view


def _cue_for(db, project, run, view, proof, segment_id):
    page = run.input.get("guide_page", "code")
    mode = run.input.get("guide_xray_mode", "architecture")
    if mode not in {"product", "journey", "architecture"}:
        raise HTTPException(409, "Invalid stored guide mode.")
    event_type = "focus_entity" if page == "xray" else "open_source"
    params = {
        "analysis": view.analysis_id,
        "version": view.version_id,
        "node": proof.symbol_id,
        "guide_cue": segment_id,
    }
    if page == "xray":
        params["mode"] = mode.title()
        relationship = run.input.get("relationship_id")
        if relationship:
            edge = db.get(GraphEdge, (view.analysis_id, relationship))
            if edge is None:
                raise HTTPException(409, "The selected relationship is unavailable.")
            params["relationship"] = relationship
            params["node"] = edge.source_id
            event_type = "highlight_relationship"
    else:
        params.update(file=proof.path, line=str(proof.start_line), end=str(proof.end_line))
        if page in {"understand", "learn"}:
            params["origin"] = page
    destination = "xray" if page == "xray" else "code"
    topic_id = run.input.get("topic_id")
    if page in {"understand", "learn", "xray"} and topic_id:
        analysis = db.get(ProjectAnalysis, view.analysis_id)
        if analysis is None:
            raise HTTPException(409, "The selected source analysis is unavailable.")
        topic = selected_topic(build(db, project, analysis), topic_id)
        step_id = run.input.get("step_id")
        matching = [
            item
            for item in topic.steps
            if any(
                ref.symbol_id == proof.symbol_id
                and ref.path == proof.path
                and (ref.line is None or proof.start_line <= ref.line <= proof.end_line)
                for ref in item.evidence
            )
        ]
        step = next((item for item in matching if item.id == step_id), matching[0] if matching else None)
        references = step.evidence if step else topic.evidence
        if any(ref.symbol_id == proof.symbol_id and ref.path == proof.path for ref in references):
            params["topic"] = topic.id
            if page != "xray":
                destination = page
                event_type = "select_topic"
                if step:
                    params["step"] = step.id
                    event_type = "walkthrough_step"
    target = f"/projects/{project.id}/{destination}?{urlencode(params)}"
    identity = hashlib.sha256(json.dumps([run.id, segment_id, proof.id, target]).encode()).hexdigest()[:24]
    cue = {
        "id": identity,
        "type": event_type,
        "url": target,
        "project_id": project.id,
        "version_id": view.version_id,
        "analysis_id": view.analysis_id,
        "path": proof.path,
        "node_id": params["node"],
        "start_line": proof.start_line,
        "end_line": proof.end_line,
        **({"topic_id": params["topic"]} if "topic" in params else {}),
        **({"step_id": params["step"]} if "step" in params else {}),
    }
    return cue


def segments_for(db: Session, project: Project, user: User, run_id: str):
    run, view = checked_job(db, project, user, run_id)
    result = view.result
    proofs = {proof.id: proof for proof in result.evidence}
    segments = []
    for claim in result.claims:
        if not claim.evidence_ids or not set(claim.evidence_ids) <= proofs.keys():
            raise HTTPException(409, "The spoken segment has no verifiable source.")
        proof = proofs[claim.evidence_ids[0]]
        cue = _cue_for(db, project, run, view, proof, claim.id)
        segments.append(
            {"id": claim.id, "kind": "claim", "text": claim.text, "evidence_ids": claim.evidence_ids, "cue": cue}
        )
    if not result.claims:
        segments.append(
            {
                "id": "abstention",
                "kind": "status",
                "text": (
                    "The verified source does not establish that answer. "
                    "You can read the supplied evidence or ask a narrower question."
                ),
                "evidence_ids": [],
                "cue": None,
            }
        )
    if result.teaching:
        if run.input.get("level") == "beginner" and result.claims:
            segments.append(
                {
                    "id": "concept",
                    "kind": "reference_glossary",
                    "text": result.teaching.concept_definition,
                    "evidence_ids": [],
                    "cue": None,
                }
            )
        reading = result.teaching.next_reading
        if not set(reading.evidence_ids) <= proofs.keys():
            raise HTTPException(409, "The reading guidance has invalid citations.")
        segments.append(
            {
                "id": "next",
                "kind": "reading_action",
                "origin": "structured_reading_target"
                if reading.support_check == "structured_reading_target_validated"
                else "ai_interpretation",
                "text": reading.text,
                "evidence_ids": reading.evidence_ids,
                "cue": _cue_for(db, project, run, view, proofs[reading.evidence_ids[0]], "next")
                if reading.evidence_ids
                else None,
            }
        )
    return {
        "run_id": run.id,
        "version_id": view.version_id,
        "analysis_id": view.analysis_id,
        "segments": segments,
        "result": result.model_dump(mode="json"),
        "synchronization": "validated-segment-boundary",
    }


@router.get("/turns/{run_id}/segments")
def segments(
    run_id: UUID,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return segments_for(db, project, user, str(run_id))


class SegmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    segment_id: str = Field(min_length=1, max_length=30)
    version_id: UUID
    analysis_id: UUID


def require_current(view: dict, payload: SegmentRequest) -> None:
    if (view["version_id"], view["analysis_id"]) != (str(payload.version_id), str(payload.analysis_id)):
        raise HTTPException(409, "The guide response belongs to a different immutable source context.")


@router.post("/speech")
def speech(
    payload: SegmentRequest,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    started = time.monotonic()
    view = segments_for(db, project, user, str(payload.run_id))
    require_current(view, payload)
    segment = next((item for item in view["segments"] if item["id"] == payload.segment_id), None)
    if segment is None:
        raise NotFoundError("The requested spoken segment is unavailable.")
    text = segment["text"]
    # An audio cache is never authority: segments_for above rechecks current
    # ownership, version, policy and source bytes, including on every hit.
    cache_key = (
        project.organization_id,
        project.id,
        user.id,
        str(payload.run_id),
        str(payload.version_id),
        str(payload.analysis_id),
        payload.segment_id,
        hashlib.sha256(json.dumps(segment, sort_keys=True).encode()).hexdigest(),
    )
    db.rollback()
    try:
        runtime = speech_runtime()
        runtime.verify("tts")
        audio = speech_cache.get(cache_key)
        cache_hit = audio is not None
        if audio is None:
            audio = runtime.synthesize(text)
    except SpeechBusy as error:
        return JSONResponse(
            {"code": "local_speech_busy", "detail": str(error), "retry_after_ms": 250},
            status_code=429,
            headers=PRIVATE,
        )
    except SpeechUnavailable as error:
        raise HTTPException(503, str(error)) from None
    except ValueError:
        raise HTTPException(409, "The verified segment cannot be spoken safely.") from None
    # Model generation is slow enough that authorization/withholding can change meanwhile.
    require_project_access(db, project_id=project.id, user=user)
    current = segments_for(db, project, user, str(payload.run_id))
    require_current(current, payload)
    if not any(item["id"] == payload.segment_id and item["text"] == text for item in current["segments"]):
        raise HTTPException(409, "The spoken segment changed while audio was generated.")
    if not cache_hit:
        speech_cache.put(cache_key, audio)
    return Response(
        audio.wav,
        media_type="audio/wav",
        headers={
            **PRIVATE,
            "X-Speech-Generation-Ms": "0" if cache_hit else str(audio.elapsed_ms),
            "X-Speech-Cache": "hit" if cache_hit else "miss",
            "X-Speech-Preparation-Ms": str(round((time.monotonic() - started) * 1000)),
            "X-Audio-Duration-Ms": str(audio.audio_ms),
            "X-Speech-Model": audio.model,
            "X-Speech-Voice": audio.voice,
            "X-Segment-Id": payload.segment_id,
        },
    )


class CueRequest(SegmentRequest):
    cue_id: str = Field(pattern=r"^[a-f0-9]{24}$")


@router.post("/navigation")
def navigation(
    payload: CueRequest,
    response: Response,
    project: Project = Depends(get_authorized_project),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    view = segments_for(db, project, user, str(payload.run_id))
    require_current(view, payload)
    cue = next((item["cue"] for item in view["segments"] if item["id"] == payload.segment_id and item["cue"]), None)
    if cue is None or cue["id"] != payload.cue_id:
        raise NotFoundError("The navigation event is not authorized for this segment.")
    response.headers.update(PRIVATE)
    return cue
