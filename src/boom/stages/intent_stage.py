"""
STAGE 1 — INTENT.

Reuses the existing intent parser as-is (src/intent_parser/parser.py) —
this file contains no LLM logic of its own. Output is the same validated
PluginManifest contract the parser has always produced.
"""
from typing import Any, Dict

from src.intent_parser.parser import parse_intent

from ..exceptions import StageExecutionError
from ..models import BoomRun, BoomStage
from ..models.enums import StageName
from .base import BaseStage, StageContext, StageOutcome, StageResult


class IntentStage(BaseStage):
    name = StageName.INTENT

    def build_input(self, run: BoomRun, stages_by_name: Dict[StageName, BoomStage]) -> Dict[str, Any]:
        return {"description": (run.input or {}).get("description", "")}

    def execute(self, ctx: StageContext) -> StageResult:
        description = (ctx.stage.input or {}).get("description", "")
        if not description.strip():
            raise StageExecutionError("Intent stage requires a non-empty description.", retryable=False)
        try:
            manifest = parse_intent(description)
        except StageExecutionError:
            raise  # already a structured, intentional signal — don't re-wrap it
        except Exception as e:
            # Covers both malformed-LLM-output (ValueError from the parser)
            # and transient provider errors — both are worth a bounded retry.
            raise StageExecutionError(f"Intent parsing failed: {e}", retryable=True) from e
        return StageResult(outcome=StageOutcome.SUCCEEDED, output={"manifest": manifest})
