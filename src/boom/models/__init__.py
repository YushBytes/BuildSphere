"""
Import every Boom model module here so SQLAlchemy's declarative registry
resolves string-based relationship() references, and so a single import of
this package (or anything that imports it transitively — the platform API
router does) registers the full Boom schema on `Base.metadata` for
`create_all()` / Alembic.
"""
from src.platform.database.base import Base
from .enums import BoomRunStatus, StageName, StageStatus
from .run import BoomRun
from .stage import BoomStage
from .event import BoomEvent

__all__ = [
    "Base",
    "BoomRun",
    "BoomStage",
    "BoomEvent",
    "BoomRunStatus",
    "StageName",
    "StageStatus",
]
