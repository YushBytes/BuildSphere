"""Owner-only planning for project erasure. This module never deletes data."""

from sqlalchemy import func, inspect, literal, or_, select, union_all
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from src.platform.database.base import Base
from src.platform.models import Project

_RETAINED = {"platform_audit_logs"}
_SETTLED = {
    "platform_jobs": ("status", {"succeeded", "failed", "cancelled"}),
    "boom_runs": ("status", {"done", "failed", "cancelled"}),
    "agent_executions": ("status", {"succeeded", "failed", "cancelled"}),
    "boom_workflow_runs": ("status", {"completed", "failed", "cancelled"}),
    "sandbox_jobs": ("status", {"completed", "failed", "cancelled", "expired"}),
    "pi_preview_sessions": ("stage", {"stopped", "unavailable", "unsupported"}),
    "pi_user_testing_sessions": ("status", {"passed", "failed", "cancelled", "review"}),
    "pi_backend_testing_runs": ("status", {"passed", "failed", "cancelled", "review"}),
}


def inventory(db: Session, project: Project) -> dict:
    """Count directly attributed rows and identify dependent tables for the erasure plan."""
    tables = Base.metadata.tables
    installed = set(inspect(db.connection()).get_table_names())
    direct = {table.name: table for table in tables.values() if "project_id" in table.c and table.name not in _RETAINED}
    missing = sorted(direct.keys() - installed)
    available = {name: table for name, table in direct.items() if name in installed}
    if available:
        counts = dict(
            db.execute(
                union_all(
                    *[
                        select(literal(name), func.count()).select_from(table).where(table.c.project_id == project.id)
                        for name, table in sorted(available.items())
                    ]
                )
            )
            .tuples()
            .all()
        )
    else:
        counts = {}
    active = {}
    for name, (column, settled) in _SETTLED.items():
        table = available.get(name)
        if table is None:
            continue
        condition: ColumnElement[bool] = table.c[column].not_in(settled)
        if "slot" in table.c:
            condition = or_(condition, table.c.slot.is_not(None))
        if "cleanup_status" in table.c:
            condition = or_(condition, table.c.cleanup_status != "done")
        active[name] = db.scalar(
            select(func.count()).select_from(table).where(table.c.project_id == project.id, condition)
        )
    descendants = set(direct) | {Project.__tablename__}
    while True:
        expanded = descendants | {
            table.name
            for table in tables.values()
            if table.name not in _RETAINED
            and any(
                fk.parent.name != "organization_id" and fk.column.table.name in descendants for fk in table.foreign_keys
            )
        }
        if expanded == descendants:
            break
        descendants = expanded
    return {
        "project_id": project.id,
        "direct_record_counts": counts,
        "missing_schema_tables": missing,
        "active_or_unclean_work": active,
        "dependent_tables": sorted(descendants - direct.keys() - {Project.__tablename__}),
        "external_storage": [
            "project workspace and content-addressed files",
            "managed secret values",
            "runtime resources",
        ],
        "retention": ["organization audit records", "authorized backup copies until retention expiry"],
        "qualification": "Planning inventory only. Counts exclude indirect rows and external copies.",
    }
