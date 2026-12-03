"""
Boom's planning/dependency-validation layer.

Split into two deliberate steps because plugin resolution is intent-
derived in this codebase (the LLM decides `manifest.plugins`, see
src/intent_parser/parser.py) — it cannot be known before the intent stage
runs:

1. `build_initial_plan()` — pure, deterministic, called at run-creation
   time (before any stage executes). Same normalized input always
   produces the same stage list/skip decisions.
2. `resolve_plugins()` — called by the executor right after the intent
   stage succeeds, against the Phase 1 Plugin Registry (the single source
   of truth — see src/platform/registry/). Detects unknown/inactive/
   duplicate plugins and missing-dependency/incompatible-combination
   issues using an extensible manifest-metadata contract
   (`depends_on` / `incompatible_with`) that the current registry doesn't
   populate yet, but is ready for when it does.
"""
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from src.platform.models.enums import PluginStatus
from src.platform.repositories import plugins as plugins_repo

from ..exceptions import PlanValidationError
from ..stages.registry import STAGE_SEQUENCE
from ..models.enums import StageName

PLAN_VERSION = "1"


def build_initial_plan(run_input: Dict[str, Any]) -> Dict[str, Any]:
    description = (run_input.get("description") or "").strip()
    figma_tags = sorted({t.strip() for t in (run_input.get("figma_tags") or []) if t and t.strip()})

    stages = [
        {"name": name.value, "will_skip": name == StageName.FIGMA and not figma_tags}
        for name in STAGE_SEQUENCE
    ]

    return {
        "version": PLAN_VERSION,
        "normalized_input": {"description": description, "figma_tags": figma_tags},
        "stages": stages,
        # Filled in by resolve_plugins() once the intent stage has run.
        "plugins": None,
    }


def resolve_plugins(db: Session, *, manifest: Dict[str, Any]) -> Dict[str, Any]:
    from datetime import datetime, timezone

    plugin_slugs = manifest.get("plugins")
    if not isinstance(plugin_slugs, list):
        raise PlanValidationError("Intent manifest is missing a valid 'plugins' list.")

    seen = set()
    duplicates = set()
    for slug in plugin_slugs:
        if slug in seen:
            duplicates.add(slug)
        seen.add(slug)
    if duplicates:
        raise PlanValidationError(f"Duplicate plugin(s) in manifest: {sorted(duplicates)}")

    resolved = []
    for slug in plugin_slugs:
        plugin = plugins_repo.get_by_slug(db, slug)
        if plugin is None:
            raise PlanValidationError(f"Unknown plugin: {slug!r} is not registered.")
        if plugin.status != PluginStatus.ACTIVE:
            raise PlanValidationError(f"Plugin {slug!r} is not active ({plugin.status.value}).")
        resolved.append(plugin)

    resolved_slugs = {p.slug for p in resolved}
    for plugin in resolved:
        manifest_meta = plugin.manifest if isinstance(plugin.manifest, dict) else {}

        missing = [d for d in manifest_meta.get("depends_on", []) if d not in resolved_slugs]
        if missing:
            raise PlanValidationError(
                f"Plugin {plugin.slug!r} is missing required dependency: {sorted(missing)}"
            )

        conflicting = [c for c in manifest_meta.get("incompatible_with", []) if c in resolved_slugs]
        if conflicting:
            raise PlanValidationError(
                f"Plugin {plugin.slug!r} is incompatible with: {sorted(conflicting)}"
            )

    return {
        "plugins": sorted(p.slug for p in resolved),
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }
