from pydantic import BaseModel, field_validator
from typing import List
from .blueprints import VALID_PLUGINS, VALID_BUSINESS_TYPES


class PluginManifest(BaseModel):
    business_type: str
    business_name: str
    plugins: List[str]
    db_tables: List[str]
    ui_components: List[str]
    api_routes: List[str]
    env_vars: List[str]
    confidence: float = 1.0

    @field_validator("business_type")
    @classmethod
    def validate_business_type(cls, v):
        v = v.lower().strip()
        if v not in VALID_BUSINESS_TYPES:
            return "other"
        return v

    @field_validator("plugins")
    @classmethod
    def validate_plugins(cls, v):
        clean = []
        for plugin in v:
            plugin = plugin.lower().strip()
            if plugin in VALID_PLUGINS:
                clean.append(plugin)
        if "google_auth" not in clean:
            clean.insert(0, "google_auth")
        return list(dict.fromkeys(clean))

    @field_validator("db_tables", "ui_components", "api_routes", "env_vars")
    @classmethod
    def clean_list(cls, v):
        return [item.strip() for item in v if item.strip()]