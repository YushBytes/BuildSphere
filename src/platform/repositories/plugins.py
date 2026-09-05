from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from src.platform.models import Plugin, ProjectPlugin


def upsert(db: Session, *, slug: str, name: str, description: Optional[str],
           version: str, category: str, manifest: dict) -> Plugin:
    plugin = get_by_slug(db, slug)
    if plugin is None:
        plugin = Plugin(slug=slug, name=name, description=description,
                         version=version, category=category, manifest=manifest)
        db.add(plugin)
    else:
        plugin.name = name
        plugin.description = description
        plugin.version = version
        plugin.category = category
        plugin.manifest = manifest
    db.flush()
    return plugin


def get_by_id(db: Session, plugin_id: str) -> Optional[Plugin]:
    return db.get(Plugin, plugin_id)


def get_by_slug(db: Session, slug: str) -> Optional[Plugin]:
    return db.execute(select(Plugin).where(Plugin.slug == slug)).scalar_one_or_none()


def list_all(db: Session) -> List[Plugin]:
    return list(db.execute(select(Plugin).order_by(Plugin.slug)).scalars())


def get_project_plugin(db: Session, *, project_id: str, plugin_id: str) -> Optional[ProjectPlugin]:
    return db.execute(
        select(ProjectPlugin).where(
            ProjectPlugin.project_id == project_id, ProjectPlugin.plugin_id == plugin_id
        )
    ).scalar_one_or_none()


def list_project_plugins(db: Session, project_id: str) -> List[ProjectPlugin]:
    return list(
        db.execute(
            select(ProjectPlugin)
            .options(joinedload(ProjectPlugin.plugin))
            .where(ProjectPlugin.project_id == project_id)
            .order_by(ProjectPlugin.created_at)
        ).scalars()
    )
