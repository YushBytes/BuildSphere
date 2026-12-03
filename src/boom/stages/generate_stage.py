"""
STAGE 3 — GENERATE.

Reuses the existing code generator as-is (src/code_generator/generator.py).
This is orchestration, not a new build system: the stage's output is
whatever `generate_project()` already contracts to return (a summary of
files that would exist), not a claim that the output is production-ready.
Phase 3's assembly sandbox is a separate, later system.
"""
from typing import Any, Dict

from src.code_generator.generator import generate_project

from ..exceptions import StageExecutionError
from ..models import BoomRun, BoomStage
from ..models.enums import StageName, StageStatus
from .base import BaseStage, StageContext, StageOutcome, StageResult


class GenerateStage(BaseStage):
    name = StageName.GENERATE

    def build_input(self, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> Dict[str, Any]:
        intent_stage = stages_by_name.get(StageName.INTENT)
        manifest = (intent_stage.output or {}).get("manifest", {}) if intent_stage else {}

        figma_stage = stages_by_name.get(StageName.FIGMA)
        tag_results = []
        if figma_stage is not None and figma_stage.status == StageStatus.SUCCEEDED:
            tag_results = (figma_stage.output or {}).get("components", [])

        return {"manifest": manifest, "tag_results": tag_results}

    def execute(self, ctx: StageContext) -> StageResult:
        manifest = (ctx.stage.input or {}).get("manifest") or {}
        tag_results = (ctx.stage.input or {}).get("tag_results") or []

        if not manifest:
            raise StageExecutionError(
                "Cannot generate a project without a resolved intent manifest.", retryable=False
            )
        try:
            summary = generate_project(manifest, tag_results)
        except StageExecutionError:
            raise  # already a structured, intentional signal — don't re-wrap it
        except Exception as e:
            raise StageExecutionError(f"Code generation failed: {e}", retryable=True) from e
        return StageResult(outcome=StageOutcome.SUCCEEDED, output={"summary": summary})
