from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict

from src.platform.models.enums import PluginStatus, ProjectPluginStatus


class PluginRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    description: Optional[str]
    version: str
    category: str
    status: PluginStatus
    manifest: Dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ProjectPluginEnable(BaseModel):
    plugin_slug: str
    configuration: Dict[str, Any] = {}


class ProjectPluginRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    plugin_id: str
    version: str
    configuration: Dict[str, Any]
    status: ProjectPluginStatus
    created_at: datetime
    updated_at: datetime
    plugin: PluginRead
