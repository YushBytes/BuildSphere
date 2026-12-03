"""
Fixed, bounded enums for the Boom schema.

`StageName` is deliberately a closed enum, not a free-form string — it is
used as an allowlist key into the stage registry (src/boom/stages/registry.py)
so a run's persisted stage name can never be used to dynamically dispatch
into arbitrary Python code.
"""
import enum


class BoomRunStatus(str, enum.Enum):
    PENDING = "pending"
    PLANNING = "planning"
    ASSEMBLING = "assembling"
    BUILDING = "building"
    VALIDATING = "validating"
    # Reserved for future phases (self-healing / deployment). No Phase 2
    # code path ever transitions a run into these states yet — see
    # src/boom/state_machine/transitions.py.
    HEALING = "healing"
    DEPLOYING = "deploying"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StageName(str, enum.Enum):
    INTENT = "intent"
    FIGMA = "figma"
    GENERATE = "generate"
    VALIDATE = "validate"


class StageStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
