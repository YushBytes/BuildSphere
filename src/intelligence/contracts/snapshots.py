"""
The read-only port through which consumers (Boom) obtain stored
specification snapshots and their approvals.

Intelligence implements `SnapshotSource`; Boom depends only on this
protocol and the records below, never on Intelligence persistence.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class SnapshotRecord:
    snapshot_id: str
    project_id: str
    organization_id: str
    version: int
    content: dict[str, Any]
    content_sha256: str
    canonicalization: str
    created_at: datetime


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: str
    snapshot_id: str
    snapshot_version: int
    content_sha256: str
    canonicalization: str
    decision: str  # "approved" | "rejected"
    decided_by: str | None
    decided_at: datetime


class SnapshotSource(Protocol):
    def get_snapshot(self, project_id: str, version: int) -> SnapshotRecord | None: ...

    def get_approval(self, snapshot_id: str) -> ApprovalRecord | None: ...

    def is_current(self, record: SnapshotRecord) -> bool:
        """True if the project's idea, clarifications and artifacts are unchanged since the snapshot."""
        ...
