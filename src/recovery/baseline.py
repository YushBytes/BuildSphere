"""
Immutable recovery baselines (Phase 8).

A case works on a private *base workspace* whose revision hash must equal the
revision Quality Guardian verified. It is rebuilt from the quality run's
recorded input manifest (content-addressed blobs, verified on read) or, for
snapshot inputs, from the snapshot. The snapshot and the user's workspaces
are never modified; repairs happen in separate repair workspaces.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.config import get_settings
from src.platform.artifacts import service as artifacts
from src.quality import source as qsource
from src.quality.models import QualityEvidence, QualityRun
from src.sandbox import workspace as workspaces
from src.sandbox.models import SandboxWorkspace, SandboxWorkspaceFile

from .contracts import RecoveryError


def workspace_from_manifest(
    db: Session,
    *,
    organization_id: str,
    project_id: str,
    snapshot_id: str,
    files: list[list[Any]],
    revision_sha256: str,
    source_manifest_sha256: str,
    actor_id: str | None,
) -> SandboxWorkspace:
    rows = sorted((str(p), str(s), int(n)) for p, s, n in files)
    if workspaces.revision_hash([(p, s) for p, s, _ in rows]) != revision_sha256:
        raise RecoveryError("BASELINE_INTEGRITY_FAILED", "The recorded input manifest does not match its revision.")
    ws = SandboxWorkspace(
        organization_id=organization_id,
        project_id=project_id,
        snapshot_id=snapshot_id,
        source_manifest_sha256=source_manifest_sha256,
        revision=1,
        revision_sha256=revision_sha256,
        status="active",
        file_count=len(rows),
        total_bytes=sum(n for _, _, n in rows),
        expires_at=datetime.now(UTC) + timedelta(hours=get_settings().sandbox_workspace_ttl_hours),
        created_by=actor_id,
    )
    db.add(ws)
    db.flush()
    db.bulk_insert_mappings(
        SandboxWorkspaceFile.__mapper__,
        [
            {"workspace_id": ws.id, "path": p, "sha256": s, "size_bytes": n, "origin": "snapshot", "revision": 1}
            for p, s, n in rows
        ],
    )
    return ws


def from_quality_run(db: Session, q: QualityRun, actor_id: str | None) -> SandboxWorkspace:
    ev = (
        db.execute(
            select(QualityEvidence).where(
                QualityEvidence.quality_run_id == q.id, QualityEvidence.kind == "input_manifest"
            )
        )
        .scalars()
        .first()
    )
    if ev is not None and ev.artifact_id:
        row = artifacts.get_for_project(db, q.project_id, ev.artifact_id)
        if row is None:
            raise RecoveryError("BASELINE_UNAVAILABLE", "The quality run's input manifest is missing.")
        try:
            doc = json.loads(artifacts.read(db, row).data)
        except artifacts.ArtifactIntegrityError:
            raise RecoveryError("BASELINE_INTEGRITY_FAILED", "The input manifest failed verification.") from None
        return workspace_from_manifest(
            db,
            organization_id=q.organization_id,
            project_id=q.project_id,
            snapshot_id=q.snapshot_id,
            files=doc["files"],
            revision_sha256=q.revision_sha256,
            source_manifest_sha256=str((q.input_identity or {}).get("manifest_sha256") or ""),
            actor_id=actor_id,
        )
    if q.input_kind == "snapshot":
        ws, _ = qsource.create_verification_workspace(
            db,
            organization_id=q.organization_id,
            project_id=q.project_id,
            snapshot_id=q.snapshot_id,
            workspace_id=None,
            workspace_revision=None,
            actor_id=actor_id,
        )
        if ws.revision_sha256 != q.revision_sha256:
            raise RecoveryError("BASELINE_MISMATCH", "The snapshot no longer reproduces the verified revision.")
        return ws
    raise RecoveryError("BASELINE_UNAVAILABLE", "The verified input cannot be reconstructed for this quality run.")


def manifest_document(db: Session, ws: SandboxWorkspace) -> dict[str, Any]:
    files = workspaces.files_of(db, ws)
    return {
        "schema": "buildsphere.workspace-manifest/1",
        "workspace_id": ws.id,
        "revision_sha256": ws.revision_sha256,
        "files": [[f.path, f.sha256, f.size_bytes] for f in files],
    }
