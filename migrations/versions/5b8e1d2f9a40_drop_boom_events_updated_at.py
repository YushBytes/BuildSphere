"""drop boom_events.updated_at (model/migration drift)

Migration c4f2a8d91b3e created boom_events.updated_at as NOT NULL, but the
BoomEvent model has no such column (events are immutable, append-only), so
every event insert failed on a migrated database. `alembic check` reported
the drift; this aligns the schema with the model.

Revision ID: 5b8e1d2f9a40
Revises: c4f2a8d91b3e
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b8e1d2f9a40"
down_revision: Union[str, None] = "c4f2a8d91b3e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("boom_events") as batch_op:
        batch_op.drop_column("updated_at")


def downgrade() -> None:
    # Restore the column exactly as c4f2a8d91b3e defined it (NOT NULL); the
    # server default backfills rows written while it was absent.
    with op.batch_alter_table("boom_events") as batch_op:
        batch_op.add_column(
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        )
