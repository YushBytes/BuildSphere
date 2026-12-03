"""
STAGE 2 — FIGMA.

Reuses the existing Figma tag classifier as-is
(src/figma_classifier/classifier.py). Real Figma REST ingestion is not
part of Phase 2 — this stage only classifies whatever tags the caller
already supplied on the run's input. No tags -> SKIPPED, not failed.
"""
from typing import Any, Dict

from src.figma_classifier.classifier import classify_figma_file

from ..exceptions import StageExecutionError
from ..models import BoomRun, BoomStage
from ..models.enums import StageName
from .base import BaseStage, StageContext, StageOutcome, StageResult


class FigmaStage(BaseStage):
    name = StageName.FIGMA

    def build_input(self, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> Dict[str, Any]:
        return {"figma_tags": (run.input or {}).get("figma_tags") or []}

    def execute(self, ctx: StageContext) -> StageResult:
        tags = (ctx.stage.input or {}).get("figma_tags") or []
        if not tags:
            return StageResult(outcome=StageOutcome.SKIPPED, output={"reason": "no_figma_input"})
        try:
            classification = classify_figma_file(tags)
        except StageExecutionError:
            raise  # already a structured, intentional signal — don't re-wrap it
        except Exception as e:
            raise StageExecutionError(f"Figma classification failed: {e}", retryable=True) from e
        return StageResult(outcome=StageOutcome.SUCCEEDED, output=classification)
