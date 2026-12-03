"""Tests for src/boom/services/planner.py — deterministic plan + dependency validation."""
import pytest
from sqlalchemy.orm import Session

from src.boom.exceptions import PlanValidationError
from src.boom.services import planner
from src.boom.models.enums import StageName
from src.platform.services.plugins import sync_registry


def _manifest(plugins):
    return {
        "business_type": "gym", "business_name": "IronWorks", "plugins": plugins,
        "db_tables": [], "ui_components": [], "api_routes": [], "env_vars": [],
    }


# ── build_initial_plan: pure, deterministic ─────────────────────────────
def test_initial_plan_is_deterministic_for_same_input():
    run_input = {"description": " A gym app ", "figma_tags": ["b", "a", "a"]}
    plan1 = planner.build_initial_plan(run_input)
    plan2 = planner.build_initial_plan(run_input)
    assert plan1 == plan2


def test_initial_plan_marks_figma_stage_skip_when_no_tags():
    plan = planner.build_initial_plan({"description": "x", "figma_tags": []})
    figma = next(s for s in plan["stages"] if s["name"] == StageName.FIGMA.value)
    assert figma["will_skip"] is True


def test_initial_plan_does_not_skip_figma_when_tags_present():
    plan = planner.build_initial_plan({"description": "x", "figma_tags": ["#Tag"]})
    figma = next(s for s in plan["stages"] if s["name"] == StageName.FIGMA.value)
    assert figma["will_skip"] is False


def test_initial_plan_stage_order_matches_registry_sequence():
    plan = planner.build_initial_plan({"description": "x", "figma_tags": []})
    names = [s["name"] for s in plan["stages"]]
    assert names == ["intent", "figma", "generate", "validate"]


def test_initial_plan_plugins_unresolved_until_after_intent_stage():
    plan = planner.build_initial_plan({"description": "x", "figma_tags": []})
    assert plan["plugins"] is None


# ── resolve_plugins: dependency validation ──────────────────────────────
def test_resolve_plugins_happy_path(db: Session):
    sync_registry(db)
    result = planner.resolve_plugins(db, manifest=_manifest(["google_auth", "booking"]))
    assert result["plugins"] == ["booking", "google_auth"]  # deterministic (sorted) output
    assert "resolved_at" in result


def test_resolve_plugins_unknown_plugin_rejected(db: Session):
    sync_registry(db)
    with pytest.raises(PlanValidationError, match="Unknown plugin"):
        planner.resolve_plugins(db, manifest=_manifest(["google_auth", "not_a_real_plugin"]))


def test_resolve_plugins_duplicate_plugin_rejected(db: Session):
    sync_registry(db)
    with pytest.raises(PlanValidationError, match="Duplicate plugin"):
        planner.resolve_plugins(db, manifest=_manifest(["google_auth", "google_auth"]))


def test_resolve_plugins_inactive_plugin_rejected(db: Session):
    from src.platform.models import Plugin, PluginStatus
    sync_registry(db)
    plugin = db.query(Plugin).filter(Plugin.slug == "booking").one()
    plugin.status = PluginStatus.DEPRECATED
    db.commit()

    with pytest.raises(PlanValidationError, match="not active"):
        planner.resolve_plugins(db, manifest=_manifest(["google_auth", "booking"]))


def test_resolve_plugins_missing_dependency_rejected(db: Session):
    from src.platform.models import Plugin
    sync_registry(db)
    plugin = db.query(Plugin).filter(Plugin.slug == "booking").one()
    plugin.manifest = {**plugin.manifest, "depends_on": ["subscription"]}
    db.commit()

    with pytest.raises(PlanValidationError, match="missing required dependency"):
        planner.resolve_plugins(db, manifest=_manifest(["google_auth", "booking"]))


def test_resolve_plugins_dependency_satisfied_passes(db: Session):
    from src.platform.models import Plugin
    sync_registry(db)
    plugin = db.query(Plugin).filter(Plugin.slug == "booking").one()
    plugin.manifest = {**plugin.manifest, "depends_on": ["subscription"]}
    db.commit()

    result = planner.resolve_plugins(db, manifest=_manifest(["google_auth", "booking", "subscription"]))
    assert result["plugins"] == ["booking", "google_auth", "subscription"]


def test_resolve_plugins_incompatible_combination_rejected(db: Session):
    from src.platform.models import Plugin
    sync_registry(db)
    plugin = db.query(Plugin).filter(Plugin.slug == "booking").one()
    plugin.manifest = {**plugin.manifest, "incompatible_with": ["class_scheduler"]}
    db.commit()

    with pytest.raises(PlanValidationError, match="incompatible"):
        planner.resolve_plugins(db, manifest=_manifest(["google_auth", "booking", "class_scheduler"]))


def test_resolve_plugins_malformed_manifest_rejected(db: Session):
    sync_registry(db)
    with pytest.raises(PlanValidationError, match="missing a valid 'plugins' list"):
        planner.resolve_plugins(db, manifest={"business_type": "gym"})
