"""
The allowlisted stage registry.

The executor resolves a persisted `BoomStage.name` (a closed DB enum, not
free text) through `get_stage()` — there is no dynamic dispatch (getattr,
eval, importlib) anywhere in Boom that a user- or LLM-controlled string
could reach. This is the security boundary called out in Section 20 of
the Phase 2 brief.
"""
from typing import Dict, List

from ..exceptions import UnknownStageError
from ..models.enums import BoomRunStatus, StageName
from .base import BaseStage
from .figma_stage import FigmaStage
from .generate_stage import GenerateStage
from .intent_stage import IntentStage
from .validate_stage import ValidateStage

STAGE_SEQUENCE: List[StageName] = [
    StageName.INTENT,
    StageName.FIGMA,
    StageName.GENERATE,
    StageName.VALIDATE,
]

STAGE_REGISTRY: Dict[StageName, BaseStage] = {
    StageName.INTENT: IntentStage(),
    StageName.FIGMA: FigmaStage(),
    StageName.GENERATE: GenerateStage(),
    StageName.VALIDATE: ValidateStage(),
}

# The BoomRunStatus a run is in while each stage executes — see
# src/boom/state_machine/transitions.py for the legal transition table.
STAGE_RUN_STATE: Dict[StageName, BoomRunStatus] = {
    StageName.INTENT: BoomRunStatus.PLANNING,
    StageName.FIGMA: BoomRunStatus.ASSEMBLING,
    StageName.GENERATE: BoomRunStatus.BUILDING,
    StageName.VALIDATE: BoomRunStatus.VALIDATING,
}

DEFAULT_MAX_ATTEMPTS: Dict[StageName, int] = {
    StageName.INTENT: 3,
    StageName.FIGMA: 3,
    StageName.GENERATE: 3,
    StageName.VALIDATE: 1,
}


def get_stage(name: StageName) -> BaseStage:
    try:
        return STAGE_REGISTRY[name]
    except KeyError:
        raise UnknownStageError(f"No stage registered for {name!r}.")
