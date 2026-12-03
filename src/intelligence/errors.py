"""Intelligence domain errors. The API maps each to an HTTP status (src/intelligence/api.py)."""
from typing import List, Optional


class IntelligenceError(Exception):
    pass


class PreconditionFailed(IntelligenceError):
    """A prerequisite artifact is missing (e.g. generating an SRS before requirements exist)."""


class ArtifactNotFound(IntelligenceError):
    pass


class VersionConflict(IntelligenceError):
    """A concurrent write took the same version number; the client may retry."""


class GenerationLimitExceeded(IntelligenceError):
    """The project's rolling-hour LLM generation budget is used up."""


class IntelligenceOutputError(IntelligenceError):
    """
    The model's output could not be turned into a valid artifact after the
    allowed repair attempts. `issues` are validation messages (field paths
    and constraint descriptions) — never the raw model output.
    """

    def __init__(self, task: str, issues: Optional[List[str]] = None):
        self.task = task
        self.issues = (issues or [])[:10]
        super().__init__(f"The AI provider returned invalid output for {task}.")
