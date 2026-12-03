"""
The contract every Boom stage implements. Stages are pure orchestration
glue around the existing AI/ML sub-service — none of them call an LLM,
write files, or touch the database directly except through what the
reused Phase 0 functions already do.
"""
import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from src.platform.models.project import Project

from ..models import BoomRun, BoomStage
from ..models.enums import StageName


class StageOutcome(str, enum.Enum):
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"


@dataclass
class StageResult:
    outcome: StageOutcome
    output: Dict[str, Any]


@dataclass
class StageContext:
    db: Session
    run: BoomRun
    stage: BoomStage
    project: Project


class BaseStage(ABC):
    name: StageName

    @abstractmethod
    def build_input(self, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> Dict[str, Any]:
        """Deterministically derive this stage's input from the run and any prior stage outputs."""

    @abstractmethod
    def execute(self, ctx: StageContext) -> StageResult:
        """
        Run the stage. Must raise `src.boom.exceptions.StageExecutionError`
        (with `retryable` set appropriately) on failure — never let a raw
        exception escape uncaught, and never return partial/ambiguous state.
        """
