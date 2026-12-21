"""
Import every model module here so SQLAlchemy's declarative registry can
resolve the string-based relationship() references between them
(e.g. Project.organization -> "Organization"), and so
`Base.metadata.create_all()` / Alembic autogenerate see the full schema
from a single import of this package.
"""
from src.platform.database.base import Base
from .enums import (
    CredentialType,
    JobStatus,
    MembershipRole,
    PluginStatus,
    ProjectPluginStatus,
    ProjectStatus,
    UserStatus,
)
from .user import User
from .organization import Organization
from .membership import OrganizationMembership
from .project import Project
from .plugin import Plugin
from .project_plugin import ProjectPlugin
from .credential import Credential
from .job import Job
from .audit_log import AuditLog
from src.platform.models.project_erasure import ProjectErasure

__all__ = [
    "Base",
    "User",
    "Organization",
    "OrganizationMembership",
    "Project",
    "Plugin",
    "ProjectPlugin",
    "Credential",
    "Job",
    "AuditLog",
    "ProjectErasure",
    "UserStatus",
    "MembershipRole",
    "ProjectStatus",
    "PluginStatus",
    "ProjectPluginStatus",
    "CredentialType",
    "JobStatus",
]
