"""
Artifact freshness, computed only from persisted revisions (never from model output).

Dependency model (each artifact records what it used in `based_on`):

    idea revision ─┐
                   ├─> requirements ──┬─> srs
    clarification ─┘                  ├─> feasibility
    revision                          ├─> technology ──┐
                                      └───────────────┴─> architecture
                                                         ↓
                                      all of the above -> specification snapshot

- requirements are stale when the idea has a newer revision, or when a
  clarification was answered or dismissed after they were generated (the
  clarification revision counts every resolution and only ever grows);
- srs / feasibility / technology are stale when they were derived from a
  requirements version other than the latest, or the latest requirements
  are themselves stale;
- architecture is additionally stale when a fresher technology stack
  exists than the one it was designed with.
Nothing unrelated is invalidated: an SRS does not go stale because the
technology stack changed.
"""

from dataclasses import dataclass, field

DERIVED_FROM_REQUIREMENTS = ("srs", "feasibility", "technology", "architecture")


@dataclass(frozen=True)
class ArtifactVersion:
    version: int
    based_on: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Freshness:
    kind: str
    version: int
    fresh: bool
    reasons: tuple[str, ...] = ()


def evaluate(
    *, idea_revision: int | None, clarification_revision: int, latest: dict[str, ArtifactVersion | None]
) -> dict[str, Freshness | None]:
    result: dict[str, Freshness | None] = {}

    req = latest.get("requirements")
    req_state: Freshness | None = None
    if req is not None:
        reasons = []
        if idea_revision is not None and req.based_on.get("idea") != idea_revision:
            reasons.append("IDEA_REVISED")
        if req.based_on.get("clarifications", 0) != clarification_revision:
            reasons.append("CLARIFICATIONS_RESOLVED")
        req_state = Freshness("requirements", req.version, not reasons, tuple(reasons))
    result["requirements"] = req_state

    def derived(kind: str) -> Freshness | None:
        art = latest.get(kind)
        if art is None:
            return None
        reasons = []
        if req is None or art.based_on.get("requirements") != req.version:
            reasons.append("REQUIREMENTS_CHANGED")
        elif req_state is not None and not req_state.fresh:
            reasons.append("REQUIREMENTS_STALE")
        return Freshness(kind, art.version, not reasons, tuple(reasons))

    for kind in ("srs", "feasibility", "technology"):
        result[kind] = derived(kind)

    arch = derived("architecture")
    tech_state, tech = result.get("technology"), latest.get("technology")
    if arch is not None and tech is not None and tech_state is not None and tech_state.fresh:
        if latest["architecture"].based_on.get("technology") != tech.version:  # type: ignore[union-attr]
            arch = Freshness("architecture", arch.version, False, (*arch.reasons, "TECHNOLOGY_CHANGED"))
    result["architecture"] = arch
    return result
