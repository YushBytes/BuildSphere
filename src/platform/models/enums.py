"""
Fixed, bounded lifecycle/category enums for the platform schema.

Kept as plain Python enums (not free-form strings) only where the set of
values is genuinely closed and unlikely to grow every time a new plugin or
job kind is added — see Plugin.category / Job.type for the free-form
counterpart.
"""
import enum


class UserStatus(str, enum.Enum):
    ACTIVE = "active"
    INVITED = "invited"
    DISABLED = "disabled"


class MembershipRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class ProjectStatus(str, enum.Enum):
    DRAFT = "draft"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"
    DEPLOYED = "deployed"


class PluginStatus(str, enum.Enum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class ProjectPluginStatus(str, enum.Enum):
    ENABLED = "enabled"
    DISABLED = "disabled"


class CredentialType(str, enum.Enum):
    API_KEY = "api_key"
    OAUTH_TOKEN = "oauth_token"
    WEBHOOK_SECRET = "webhook_secret"
    OTHER = "other"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


def enum_values(enum_cls) -> list:
    """
    `values_callable` for SQLAlchemy Enum columns: persist each member's
    VALUE ("active"), which is what the Alembic migrations define for the
    PostgreSQL enum types — not SQLAlchemy's default, the member NAME
    ("ACTIVE"). See tests/platform/test_migrated_schema.py.
    """
    return [member.value for member in enum_cls]
