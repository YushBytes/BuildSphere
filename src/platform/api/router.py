from fastapi import APIRouter, Depends

from src.auth import require_api_key
from src.workflows.workspace_api import router as workspace_router
from .audit_logs import router as audit_logs_router
from .jobs import router as jobs_router
from .organizations import router as organizations_router
from .plugins import router as plugins_router
from .projects import router as projects_router
from .runs import router as runs_router
from .users import router as users_router

# Every platform route sits behind the same Phase 0 service-level API key
# as the AI endpoints. get_current_user() (src/platform/services/auth.py)
# is a SEPARATE, additional layer identifying which platform user is
# calling — this dependency does not replace it.
platform_router = APIRouter(dependencies=[Depends(require_api_key)])

for _router in (
    users_router, organizations_router, projects_router,
    plugins_router, jobs_router, runs_router, audit_logs_router, workspace_router,
):
    platform_router.include_router(_router)
