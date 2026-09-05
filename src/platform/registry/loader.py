"""
Converts the existing PLUGIN_BLUEPRINTS product knowledge (Phase 0 asset,
untouched — see src/intent_parser/blueprints.py) into the platform's
PluginDefinition shape, so the Plugin Registry has one source of truth
instead of a second hand-maintained catalog.
"""
from typing import Dict, List

from src.intent_parser.blueprints import PLUGIN_BLUEPRINTS
from .schemas import PluginDefinition

# Lightweight categorization for the known blueprint catalog. Anything not
# listed here (e.g. a plugin added to PLUGIN_BLUEPRINTS later) falls back
# to "general" rather than requiring this map to be kept in lockstep.
_CATEGORY_BY_SLUG: Dict[str, str] = {
    "google_auth": "auth",
    "subscription": "billing",
    "class_scheduler": "scheduling",
    "inventory": "commerce",
    "waiver_signature": "legal",
    "email_alerts": "communication",
    "booking": "scheduling",
}


def load_plugin_definitions() -> List[PluginDefinition]:
    """Returns every known plugin from PLUGIN_BLUEPRINTS as a PluginDefinition."""
    definitions = []
    for slug, blueprint in PLUGIN_BLUEPRINTS.items():
        definitions.append(
            PluginDefinition(
                slug=slug,
                name=slug.replace("_", " ").title(),
                description=blueprint.get("description", ""),
                category=_CATEGORY_BY_SLUG.get(slug, "general"),
                db_tables=blueprint.get("db_tables", []),
                ui_components=blueprint.get("ui_components", []),
                api_routes=blueprint.get("api_routes", []),
                env_vars=blueprint.get("env_vars", []),
            )
        )
    return definitions
