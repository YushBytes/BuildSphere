"""
STAGE 4 — VALIDATE.

Explicitly a Phase 2 stub. No sandbox, no real build, no isolated
execution of generated code happens here — see Section 7/29 of the Phase 2
brief. Phase 3 replaces this file's `execute()` with the real thing; the
stage name/contract (input -> StageResult) does not need to change.
"""
from typing import Any, Dict

from ..models import BoomRun, BoomStage
from ..models.enums import StageName
from .base import BaseStage, StageContext, StageOutcome, StageResult


class ValidateStage(BaseStage):
    name = StageName.VALIDATE

    def build_input(self, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> Dict[str, Any]:
        return {}

    def execute(self, ctx: StageContext) -> StageResult:
        return StageResult(
            outcome=StageOutcome.SUCCEEDED,
            output={
                "status": "stubbed",
                "ready_for_phase_3": True,
                "note": (
                    "Phase 2 does not run a real isolated build/validation "
                    "pipeline. This is an explicit stub boundary — Phase 3 "
                    "replaces it with the real assembly sandbox."
                ),
            },
        )
