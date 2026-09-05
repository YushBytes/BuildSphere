from typing import List, Optional

from sqlalchemy.orm import Session

from src.platform.models import Plugin, Project, ProjectPlugin, User
from src.platform.registry import load_plugin_definitions
from src.platform.repositories import plugins as plugins_repo
from . import audit
from .errors import ConflictError, NotFoundError


def sync_registry(db: Session) -> List[Plugin]:
    """
    Upserts every plugin from the registry (PLUGIN_BLUEPRINTS-derived) into
    the platform_plugins table. Idempotent — safe to call repeatedly (this
    is what the seed command does).
    """
    synced = []
    for definition in load_plugin_definitions():
        plugin = plugins_repo.upsert(
            db,
            slug=definition.slug,
            name=definition.name,
            description=definition.description,
            version=definition.version,
            category=definition.category,
            manifest=definition.to_manifest(),
        )
        synced.append(plugin)
    db.commit()
    return synced


def list_plugins(db: Session) -> List[Plugin]:
    return plugins_repo.list_all(db)


def get_plugin(db: Session, plugin_id: str) -> Plugin:
    plugin = plugins_repo.get_by_id(db, plugin_id)
    if plugin is None:
        raise NotFoundError(f"Plugin {plugin_id} not found.")
    return plugin


def list_project_plugins(db: Session, project: Project) -> List[ProjectPlugin]:
    return plugins_repo.list_project_plugins(db, project.id)


def enable_plugin(
    db: Session, *, project: Project, plugin_slug: str, configuration: Optional[dict], actor: User
) -> ProjectPlugin:
    plugin = plugins_repo.get_by_slug(db, plugin_slug)
    if plugin is None:
        raise NotFoundError(f"Plugin {plugin_slug!r} is not registered.")

    existing = plugins_repo.get_project_plugin(db, project_id=project.id, plugin_id=plugin.id)
    if existing is not None:
        raise ConflictError(f"Plugin {plugin_slug!r} is already enabled for this project.")

    project_plugin = ProjectPlugin(
        project_id=project.id, plugin_id=plugin.id, version=plugin.version,
        configuration=configuration or {},
    )
    db.add(project_plugin)
    db.flush()

    audit.record(
        db, action="plugin.enabled", resource_type="project_plugin", resource_id=project_plugin.id,
        organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        metadata={"plugin_slug": plugin_slug},
    )
    db.commit()
    db.refresh(project_plugin)
    return project_plugin


def disable_plugin(db: Session, *, project: Project, plugin_slug: str, actor: User) -> None:
    plugin = plugins_repo.get_by_slug(db, plugin_slug)
    if plugin is None:
        raise NotFoundError(f"Plugin {plugin_slug!r} is not registered.")

    project_plugin = plugins_repo.get_project_plugin(db, project_id=project.id, plugin_id=plugin.id)
    if project_plugin is None:
        raise NotFoundError(f"Plugin {plugin_slug!r} is not enabled for this project.")

    db.delete(project_plugin)
    audit.record(
        db, action="plugin.disabled", resource_type="project_plugin", resource_id=project_plugin.id,
        organization_id=project.organization_id, project_id=project.id, user_id=actor.id,
        metadata={"plugin_slug": plugin_slug},
    )
    db.commit()
