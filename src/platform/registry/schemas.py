"""
The stable shape of a plugin definition, independent of where it came from
(today: PLUGIN_BLUEPRINTS; later: hand-authored plugins, marketplace
submissions, ...) and independent of how it's stored (today: the `Plugin`
SQLAlchemy model's `manifest` JSON column).

This is intentionally a superset of what PLUGIN_BLUEPRINTS carries today —
db_tables/ui_components/api_routes/env_vars — with room for the
provisioning-relevant fields (`environment_requirements`,
`provisioning_metadata`) that later phases will populate. Phase 1 does not
act on those fields; it only makes room for them.
"""
from typing import Any, Dict, List

from pydantic import BaseModel, Field


class PluginDefinition(BaseModel):
    slug: str
    name: str
    description: str = ""
    version: str = "1.0.0"
    category: str = "general"

    db_tables: List[str] = Field(default_factory=list)
    ui_components: List[str] = Field(default_factory=list)
    api_routes: List[str] = Field(default_factory=list)
    env_vars: List[str] = Field(default_factory=list)

    # Reserved for later phases (provisioning). Always empty in Phase 1.
    environment_requirements: Dict[str, Any] = Field(default_factory=dict)
    provisioning_metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_manifest(self) -> Dict[str, Any]:
        """The JSON blob stored in Plugin.manifest."""
        return self.model_dump(exclude={"slug", "name", "description", "version", "category"})
