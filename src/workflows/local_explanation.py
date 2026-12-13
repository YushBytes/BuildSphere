"""Durable version-bound explanations executed by the existing Boom worker."""

import hashlib
import json
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from src.boom.engine.registry import Registry, TaskContext, TaskFailure, TaskOutcome, TaskSpec, WorkflowDefinition
from src.llm.errors import LLMError
from src.llm.ollama_provider import OllamaClient
from src.platform.models import User, UserStatus
from src.platform.services.authorization import require_project_access
from src.platform.services.errors import ForbiddenError, NotFoundError
from src.project_intel import graph
from src.project_intel.explanation import explain, retrieve
from src.project_intel.foundation import scoped_analysis, source_evidence
from src.project_intel.models import GraphEdge, GraphNode
from src.project_intel.source import SourceUnavailable, read_source
from src.project_intel.understanding import Level, Purpose, build, retrieve_topic, selected_topic

WORKFLOW = "local_source_explanation"
_LOCAL_SLOT = BoundedSemaphore(1)


class ExplanationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_id: str = Field(min_length=36, max_length=36)
    analysis_id: str = Field(min_length=36, max_length=36)
    symbol_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    question: str = Field(min_length=4, max_length=500)
    purpose: Purpose = "source"
    level: Level = "developer"
    topic_id: str | None = Field(default=None, min_length=1, max_length=550)
    step_id: str | None = Field(default=None, min_length=1, max_length=100)
    regenerate: bool = False
    cached_only: bool = False
    relationship_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{24}$")
    code_kind: Literal["file", "function", "class", "selection", "walkthrough", "interview"] | None = None
    source_start: int | None = Field(default=None, ge=1, le=1000000)
    source_end: int | None = Field(default=None, ge=1, le=1000000)

    @model_validator(mode="after")
    def coherent_range(self):
        if (self.source_start is None) != (self.source_end is None):
            raise ValueError("Provide both source range endpoints.")
        if self.source_start is not None and self.source_end is not None:
            if (
                self.code_kind is None
                or self.source_end < self.source_start
                or self.source_end - self.source_start >= 80
            ):
                raise ValueError("Select an ordered source range of at most 80 lines.")
        if self.code_kind == "selection" and self.source_start is None:
            raise ValueError("Select a source range before explaining a selection.")
        if self.code_kind is not None and (self.purpose != "source" or self.relationship_id):
            raise ValueError("Code explanations use one explicit source context.")
        return self


class ExplanationInput(ExplanationRequest):
    cache_identity: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def selected_evidence(db, project, analysis, request):
    if request.code_kind:
        node = db.get(GraphNode, (analysis.id, request.symbol_id))
        if node is None or not node.path:
            raise NotFoundError("Selected code entity is not in this analysis.")
        allowed = {"file": {"file", "module"}, "function": {"function", "endpoint"}, "class": {"class"}}
        if request.code_kind in allowed and node.kind not in allowed[request.code_kind]:
            raise SourceUnavailable(422, "invalid_source_entity", "Select the corresponding stored source entity.")
        base = source_evidence(db, project, analysis, node.node_id)
        source_record, content = read_source(db, project, analysis.snapshot_id, node.path)
        lines = content.splitlines()
        start = request.source_start or node.line_start or 1
        end = request.source_end or min(node.line_end or start + 39, start + 39, len(lines))
        if (
            start > len(lines)
            or end > len(lines)
            or (
                node.kind not in {"file", "module"}
                and not ((node.line_start or 1) <= start <= end <= (node.line_end or start))
            )
        ):
            raise SourceUnavailable(422, "invalid_source_range", "The selection is outside the selected source entity.")
        # Split contiguous selected source into independently resolvable evidence ranges.
        result = []
        for first in range(start, end + 1, 16):
            last = min(first + 15, end)
            identity = [project.id, analysis.snapshot_id, analysis.id, node.node_id, source_record.sha256, first, last]
            result.append(
                base.model_copy(
                    update={
                        "id": hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
                        "start_line": first,
                        "end_line": last,
                        "lines": lines[first - 1 : last],
                    }
                )
            )
        if request.code_kind in {"function", "interview"} and start > 1:
            file_entity = db.scalar(
                select(GraphNode).where(
                    GraphNode.analysis_id == analysis.id, GraphNode.kind == "file", GraphNode.path == node.path
                )
            )
            if file_entity is not None:
                context_end = min(12, start - 1, len(lines))
                identity = [
                    project.id,
                    analysis.snapshot_id,
                    analysis.id,
                    file_entity.node_id,
                    source_record.sha256,
                    1,
                    context_end,
                ]
                result.append(
                    base.model_copy(
                        update={
                            "id": hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
                            "symbol_id": file_entity.node_id,
                            "declared_route": None,
                            "start_line": 1,
                            "end_line": context_end,
                            "lines": lines[:context_end],
                        }
                    )
                )
        if request.code_kind in {"function", "class", "interview"}:
            neighborhood = graph.traverse(
                db,
                analysis.id,
                node.node_id,
                depth=1,
                edge_kinds=["CALLS", "IMPORTS", "REFERENCES", "IMPLEMENTS"],
                direction="out",
                max_nodes=12,
            )
            for related in (neighborhood or {}).get("nodes", []):
                if related["id"] == node.node_id or not related.get("path"):
                    continue
                try:
                    related_proof = source_evidence(db, project, analysis, related["id"])
                except (NotFoundError, SourceUnavailable):
                    continue
                if not any(
                    item.file_id == related_proof.file_id
                    and item.start_line <= related_proof.start_line <= item.end_line
                    for item in result
                ):
                    result.append(related_proof)
                if len(result) >= 4:
                    break
        return result

    if request.relationship_id:
        edge = db.get(GraphEdge, (analysis.id, request.relationship_id))
        if edge is None or request.symbol_id not in {edge.source_id, edge.target_id}:
            raise NotFoundError("Relationship not found for this entity in the selected analysis.")
        proof = edge.evidence or {}
        records = []
        if proof.get("path") and isinstance(proof.get("line"), int):
            file = db.scalar(
                select(GraphNode).where(
                    GraphNode.analysis_id == analysis.id,
                    GraphNode.kind == "file",
                    GraphNode.path == proof["path"],
                )
            )
            if file:
                records.append(source_evidence(db, project, analysis, file.node_id, proof["line"]))
        for node_id in dict.fromkeys([request.symbol_id, edge.source_id, edge.target_id]):
            try:
                record = source_evidence(db, project, analysis, node_id)
            except (NotFoundError, SourceUnavailable):
                continue
            if record.id not in {item.id for item in records}:
                records.append(record)
        if not records:
            raise NotFoundError("This stored relationship has no resolvable source evidence.")
        return records[:3]
    if request.purpose == "source":
        return retrieve(db, project, analysis, request.symbol_id, request.question)
    if not request.topic_id:
        raise NotFoundError("Select a topic in the selected source analysis.")
    topic = selected_topic(build(db, project, analysis), request.topic_id)
    if request.step_id:
        step = next((item for item in topic.steps if item.id == request.step_id), None)
        if step is None or not step.evidence:
            raise NotFoundError("This step has no supported source evidence.")
        topic = topic.model_copy(update={"evidence": step.evidence, "steps": []})
    topic = topic.model_copy(
        update={"evidence": sorted(topic.evidence, key=lambda item: item.symbol_id != request.symbol_id)}
    )
    # A lesson teaches the selected module; generic teaching vocabulary must not
    # replace its evidence with lexically similar but unrelated declarations.
    evidence = retrieve_topic(db, project, analysis, topic, "" if request.purpose == "lesson" else request.question)
    if request.symbol_id not in {item.symbol_id for item in evidence}:
        raise NotFoundError("Selected source does not belong to this explanation topic.")
    return evidence


class GenerateExplanation:
    task_type = "project_intel.local_explanation"
    version = 1
    mode: Literal["worker", "gate"] = "worker"

    def evaluate(self, db, run, task):
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:
        request = ExplanationInput.model_validate(ctx.run_input)
        actor = ctx.db.get(User, ctx.created_by) if ctx.created_by else None
        if actor is None or actor.status != UserStatus.ACTIVE:
            raise TaskFailure("ACCESS_REVOKED", "The requesting account is no longer active.")
        try:
            project = require_project_access(ctx.db, project_id=ctx.project_id, user=actor)
            if project.organization_id != ctx.organization_id:
                raise NotFoundError("Project context changed.")
            analysis = scoped_analysis(ctx.db, project, request.version_id, request.analysis_id)
            evidence = selected_evidence(ctx.db, project, analysis, request)
            graph_context = None
            if request.relationship_id:
                edge = ctx.db.get(GraphEdge, (analysis.id, request.relationship_id))
                if edge is None:
                    raise NotFoundError("Relationship is no longer available.")
                graph_context = {
                    "id": edge.edge_id,
                    "kind": edge.kind,
                    "source": edge.source_id,
                    "target": edge.target_id,
                    "evidence": edge.evidence,
                    "semantics": "Stored static relationship; not a runtime observation or guaranteed effect.",
                }
        except (NotFoundError, ForbiddenError, SourceUnavailable):
            raise TaskFailure("SOURCE_UNAVAILABLE", "The authorized source is no longer available.") from None
        # All model work uses detached values. Release DB reads before blocking on the local service.
        ctx.db.rollback()
        ctx.raise_if_cancelled()
        if not _LOCAL_SLOT.acquire(blocking=False):
            raise TaskFailure("LOCAL_AI_BUSY", "The local model is already serving a request.", retryable=True)
        try:
            result = explain(
                OllamaClient(check=ctx.raise_if_cancelled),
                request.question,
                evidence,
                purpose=request.purpose,
                level=request.level,
                graph_context=graph_context,
                code_kind=request.code_kind,
            )
        except LLMError as error:
            raise TaskFailure("LOCAL_AI_ERROR", str(error)) from None
        finally:
            _LOCAL_SLOT.release()
        ctx.raise_if_cancelled()
        return TaskOutcome.succeeded(explanation=result.model_dump(mode="json"))


def register(registry: Registry) -> None:
    handler = GenerateExplanation()
    registry.register_handler(handler)
    registry.register_workflow(
        WorkflowDefinition(
            WORKFLOW,
            1,
            (
                TaskSpec(
                    "explain",
                    handler.task_type,
                    max_attempts=3,
                    attempt_timeout_seconds=115,
                    total_timeout_seconds=150,
                    retry_base_seconds=8,
                ),
            ),
            input_model=ExplanationInput,
        )
    )
    registry.set_workflow_owner(WORKFLOW, "local-explanation")
