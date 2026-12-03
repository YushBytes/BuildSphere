from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.platform.models import Project, User
from src.platform.schemas.plugin import PluginRead, ProjectPluginEnable, ProjectPluginRead
from src.platform.services import plugins as plugins_service
from src.platform.services.auth import get_current_user
from .deps import get_admin_project, get_authorized_project, get_db

router = APIRouter(tags=["platform-plugins"])


@router.get("/platform/plugins", response_model=List[PluginRead])
def list_plugins(db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return plugins_service.list_plugins(db)


@router.get("/platform/plugins/{plugin_id}", response_model=PluginRead)
def get_plugin(plugin_id: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return plugins_service.get_plugin(db, plugin_id)


@router.get("/platform/projects/{project_id}/plugins", response_model=List[ProjectPluginRead])
def list_project_plugins(db: Session = Depends(get_db), project: Project = Depends(get_authorized_project)):
    return plugins_service.list_project_plugins(db, project)


@router.post("/platform/projects/{project_id}/plugins", response_model=ProjectPluginRead, status_code=201)
def enable_plugin(
    payload: ProjectPluginEnable, db: Session = Depends(get_db),
    project: Project = Depends(get_admin_project), current_user: User = Depends(get_current_user),
):
    return plugins_service.enable_plugin(
        db, project=project, plugin_slug=payload.plugin_slug,
        configuration=payload.configuration, actor=current_user,
    )


@router.delete("/platform/projects/{project_id}/plugins/{plugin_slug}", status_code=204)
def disable_plugin(
    plugin_slug: str, db: Session = Depends(get_db),
    project: Project = Depends(get_admin_project), current_user: User = Depends(get_current_user),
):
    plugins_service.disable_plugin(db, project=project, plugin_slug=plugin_slug, actor=current_user)
