"""Durable version-bound explanations executed by the existing Boom worker."""

from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.boom.engine.registry import Registry, TaskContext, TaskFailure, TaskOutcome, TaskSpec, WorkflowDefinition
from src.llm.errors import LLMError
from src.llm.ollama_provider import OllamaClient
from src.platform.models import User, UserStatus
from src.platform.services.authorization import require_project_access
from src.platform.services.errors import ForbiddenError, NotFoundError
from src.project_intel.explanation import explain, retrieve
from src.project_intel.foundation import scoped_analysis
from src.project_intel.source import SourceUnavailable

WORKFLOW = "local_source_explanation"
_LOCAL_SLOT = BoundedSemaphore(1)


class ExplanationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version_id: str = Field(min_length=36, max_length=36)
    analysis_id: str = Field(min_length=36, max_length=36)
    symbol_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    question: str = Field(min_length=4, max_length=500)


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
            evidence = retrieve(ctx.db, project, analysis, request.symbol_id, request.question)
        except (NotFoundError, ForbiddenError, SourceUnavailable):
            raise TaskFailure("SOURCE_UNAVAILABLE", "The authorized source is no longer available.") from None
        # All model work uses detached values. Release DB reads before blocking on the local service.
        ctx.db.rollback()
        ctx.raise_if_cancelled()
        if not _LOCAL_SLOT.acquire(blocking=False):
            raise TaskFailure("LOCAL_AI_BUSY", "The local model is already serving a request.", retryable=True)
        try:
            result = explain(OllamaClient(check=ctx.raise_if_cancelled), request.question, evidence)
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
