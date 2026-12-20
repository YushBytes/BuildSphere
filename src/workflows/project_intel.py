"""
Project Intelligence on Boom (Phase 5, ADR-014).

Workflow `repository_analysis@1`:

    import ─> inventory ─┬─> static ─> api_db ──┐
                         └─> dependencies ──────┴─> architecture ─> risks ─┬─> report
                                                     └─────────────> graph ┘

- `import` builds (or reuses) the immutable snapshot for the run's source.
- Every analysis step is keyed by (snapshot, analyzer version): if the step's
  output already exists it is reused (deterministic caching), so re-runs,
  retries and crash recovery never redo or duplicate work.
- Step outputs are artifacts (intermediate ones gzip-compressed); the graph
  and findings are also written to the knowledge store tables.
- Every write takes the Boom run lock and verifies the fencing token in the
  same transaction (stale workers cannot commit).
- No step executes repository code, installs anything or calls an LLM.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.acquisition.network import AcquisitionError
from src.boom.engine import (
    GateDecision,
    TaskCancelled,
    TaskContext,
    TaskFailure,
    TaskOutcome,
    TaskSpec,
    WorkflowDefinition,
)
from src.boom.engine import service as boom
from src.boom.engine.models import Task, WorkflowRun
from src.config import get_settings
from src.intelligence.contracts import canonical_bytes
from src.platform.artifacts import service as artifacts
from src.platform.artifacts.models import Artifact
from src.platform.models import Project, User
from src.platform.secrets.service import SecretError
from src.platform.services.errors import ForbiddenError, NotFoundError
from src.project_intel import architecture, docs, graph, risks, service
from src.project_intel.analyzers import ANALYZER_VERSION
from src.project_intel.github import GitHubClient
from src.project_intel.models import Finding, ProjectAnalysis, RepositorySnapshot, SnapshotFile

from .acquisition import github_client, public_document

WORKFLOW = "repository_analysis"
T = TypeVar("T")


def repository_analysis_workflow() -> WorkflowDefinition:
    def step(key: str, *after: str, attempts: int = 3, timeout: int = 600) -> TaskSpec:
        return TaskSpec(
            key,
            f"project_intel.{key}",
            depends_on=tuple((a, "succeeded") for a in after),
            max_attempts=attempts,
            attempt_timeout_seconds=timeout,
            total_timeout_seconds=timeout * 3,
            retry_base_seconds=10.0,
            retry_cap_seconds=120.0,
        )

    return WorkflowDefinition(
        WORKFLOW,
        1,
        (
            TaskSpec(
                "import",
                "project_intel.import",
                max_attempts=4,
                attempt_timeout_seconds=900,
                total_timeout_seconds=3600,
                retry_base_seconds=30.0,
                retry_cap_seconds=300.0,
            ),
            step("inventory", "import"),
            step("static", "inventory", timeout=900),
            step("dependencies", "inventory"),
            step("api_db", "static"),
            step("architecture", "static", "dependencies", "api_db"),
            step("risks", "architecture"),
            step("graph", "architecture"),
            step("report", "risks", "graph"),
        ),
    )


def _fenced(ctx: TaskContext, session_factory: Callable[[], Session], fn: Callable[[Session], T]) -> T:
    db = session_factory()
    try:
        if not boom.holds_lease(db, ctx.run_id, ctx.task_id, ctx.fencing_token):
            db.rollback()
            raise TaskCancelled()
        result = fn(db)
        db.commit()
        return result
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _check(ctx: TaskContext) -> Callable[[], None]:
    def check() -> None:
        ctx.raise_if_cancelled()
        if ctx.remaining_seconds() is not None and (ctx.remaining_seconds() or 0) <= 0:
            raise TaskFailure("DEADLINE_EXCEEDED", "The analysis ran out of time.", retryable=False)

    return check


def snapshot_view(s: RepositorySnapshot) -> dict[str, Any]:
    return {
        "id": s.id,
        "source_type": s.source_type,
        "repository_url": s.repository_url,
        "default_branch": s.default_branch,
        "ref": s.ref,
        "commit_sha": s.commit_sha,
        "manifest_sha256": s.manifest_sha256,
        "analyzer_version": ANALYZER_VERSION,
    }


class _Base:
    version = 1
    mode: Literal["worker", "gate"] = "worker"
    task_type = ""

    def __init__(self, session_factory: Callable[[], Session]):
        self.session_factory = session_factory

    def evaluate(self, db: Session, run: WorkflowRun, task: Task) -> GateDecision:  # pragma: no cover
        raise NotImplementedError

    def run(self, ctx: TaskContext) -> TaskOutcome:  # pragma: no cover - overridden
        raise NotImplementedError


class ImportHandler(_Base):
    task_type = "project_intel.import"

    def __init__(
        self, session_factory: Callable[[], Session], github_factory: Callable[[], GitHubClient] | None = None
    ):
        super().__init__(session_factory)
        settings = get_settings()
        self.github_factory = github_factory or (
            lambda: GitHubClient(
                max_requests=settings.pi_github_max_requests, timeout=settings.pi_github_timeout_seconds
            )
        )

    def run(self, ctx: TaskContext) -> TaskOutcome:
        spec = ctx.run_input
        blobs = service.BlobStore(ctx.organization_id, ctx.project_id)
        limits = service.Limits.from_settings()
        db = ctx.db
        try:
            project = db.get(Project, ctx.project_id)
            if project is None or project.is_archived:
                raise TaskFailure(
                    "SOURCE_ACCESS_REVOKED",
                    "Restore the project before acquiring or analyzing source.",
                    retryable=False,
                )
            if spec.get("source") == "github":
                credential_ref = spec.get("credential_ref")
                client = self.github_factory()
                if credential_ref:
                    project = db.get(Project, ctx.project_id)
                    actor = db.get(User, ctx.created_by)
                    if project is None or actor is None:
                        raise TaskFailure(
                            "SOURCE_ACCESS_REVOKED",
                            "The source acquisition identity is no longer available.",
                            retryable=False,
                        )
                    client = github_client(db, project, actor, credential_ref)
                meta, result = service.import_github(
                    spec["repository_url"],
                    spec.get("ref"),
                    blobs,
                    limits,
                    client,
                    _check(ctx),
                    strategy=get_settings().pi_github_strategy,
                    expected_commit_sha=spec.get("expected_commit_sha"),
                )
            elif spec.get("source") in {"archive", "api"}:
                row = artifacts.get_for_project(db, ctx.project_id, str(spec.get("archive_artifact_id")))
                if row is None:
                    raise TaskFailure("ARCHIVE_NOT_FOUND", "The uploaded archive is missing.", retryable=False)
                try:
                    data = artifacts.read(db, row).data
                except artifacts.ArtifactIntegrityError:
                    raise TaskFailure(
                        "ARCHIVE_INTEGRITY_FAILED", "The uploaded archive failed verification.", retryable=False
                    ) from None
                meta, result = service.import_archive(data, blobs, limits, _check(ctx))
                meta["archive_artifact_id"] = row.id
                if spec.get("source") == "api":
                    meta["source_type"] = "api"
            elif spec.get("source") == "website":
                data, provenance = public_document(spec["url"])
                _check(ctx)()
                meta, result = service.import_archive(data, blobs, limits, _check(ctx))
                meta.update(provenance)
            elif spec.get("source") == "snapshot":
                snapshot = db.get(RepositorySnapshot, spec.get("snapshot_id"))
                if (
                    snapshot is None
                    or snapshot.project_id != ctx.project_id
                    or snapshot.organization_id != ctx.organization_id
                ):
                    raise TaskFailure("SNAPSHOT_MISSING", "Source version not found in this project.", retryable=False)
                return TaskOutcome.succeeded(
                    snapshot_id=snapshot.id,
                    reused_snapshot=True,
                    manifest_sha256=snapshot.manifest_sha256,
                    files=snapshot.file_count,
                )
            else:
                raise TaskFailure("INVALID_SOURCE", "Unknown import source.", retryable=False)
        except service.ImportFailure as exc:
            raise TaskFailure(exc.code, exc.message, retryable=exc.retryable) from None
        except (SecretError, AcquisitionError) as exc:
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        except (ForbiddenError, NotFoundError):
            raise TaskFailure(
                "SOURCE_ACCESS_REVOKED", "Repository acquisition permission is no longer available.", retryable=False
            ) from None
        finally:
            db.rollback()
        if not result.files:
            raise TaskFailure("REPOSITORY_EMPTY", "No files were found to analyze.", retryable=False)
        manifest_sha = service.manifest_sha256(result.files)
        languages: dict[str, int] = {}
        for f in result.files:
            if f["content_status"] == "stored":
                languages[f["language"]] = languages.get(f["language"], 0) + 1

        def write(session: Session) -> tuple[str, bool]:
            existing = session.execute(
                select(RepositorySnapshot).where(
                    RepositorySnapshot.project_id == ctx.project_id, RepositorySnapshot.manifest_sha256 == manifest_sha
                )
            ).scalar_one_or_none()
            if existing is not None:
                return existing.id, True  # identical content: the same immutable snapshot
            manifest = artifacts.register(
                session,
                organization_id=ctx.organization_id,
                project_id=ctx.project_id,
                artifact_type="repository_manifest",
                name=f"repository-manifest-{manifest_sha[:16]}.json",
                data=canonical_bytes(service.manifest_document(result.files)),
                media_type="application/json",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                attempt_number=ctx.attempt_number,
                metadata={"manifest_sha256": manifest_sha},
                created_by=ctx.created_by,
            )
            snap = RepositorySnapshot(
                organization_id=ctx.organization_id,
                project_id=ctx.project_id,
                source_type=meta["source_type"],
                repository_url=meta.get("repository_url"),
                default_branch=meta.get("default_branch"),
                ref=meta.get("ref"),
                commit_sha=meta.get("commit_sha"),
                archive_artifact_id=meta.get("archive_artifact_id"),
                archive_sha256=meta.get("archive_sha256"),
                manifest_sha256=manifest_sha,
                manifest_artifact_id=manifest.id,
                file_count=len(result.files),
                total_bytes=result.total_bytes,
                languages=dict(sorted(languages.items())),
                skipped=dict(sorted(result.skipped.items())),
                status="ready",
                import_run_id=ctx.run_id,
                created_by=ctx.created_by,
            )
            session.add(snap)
            session.flush()
            session.bulk_insert_mappings(
                SnapshotFile.__mapper__,
                [
                    {
                        "snapshot_id": snap.id,
                        "path": f["path"],
                        "sha256": f["sha256"],
                        "size_bytes": f["size_bytes"],
                        "language": f["language"],
                        "category": f["category"],
                        "line_count": f["line_count"],
                        "content_status": f["content_status"],
                    }
                    for f in result.files
                ],
            )
            return snap.id, False

        try:
            snapshot_id, reused = _fenced(ctx, self.session_factory, write)
        except IntegrityError:  # the same snapshot was created concurrently by another run
            snapshot_id, reused = _fenced(
                ctx,
                self.session_factory,
                lambda s: (
                    s.execute(
                        select(RepositorySnapshot.id).where(
                            RepositorySnapshot.project_id == ctx.project_id,
                            RepositorySnapshot.manifest_sha256 == manifest_sha,
                        )
                    ).scalar_one(),
                    True,
                ),
            )
        return TaskOutcome.succeeded(
            snapshot_id=snapshot_id,
            reused_snapshot=reused,
            manifest_sha256=manifest_sha,
            commit_sha=meta.get("commit_sha"),
            files=len(result.files),
            acquisition={**meta, "observed_at": datetime.now(UTC).isoformat()},
        )


class StepHandler(_Base):
    """One deterministic analysis step; output cached per (snapshot, analyzer version)."""

    step = ""
    json_output = True  # False: gzip-compressed intermediate payload

    def run(self, ctx: TaskContext) -> TaskOutcome:
        snapshot_id = next(
            (r["snapshot_id"] for r in ctx.dependency_results.values() if isinstance(r, dict) and r.get("snapshot_id")),
            None,
        )
        if snapshot_id is None:
            raise TaskFailure("SNAPSHOT_MISSING", "No snapshot from the import step.", retryable=False)
        analysis_id = self._analysis(ctx, snapshot_id)
        db = ctx.db
        analysis = db.get(ProjectAnalysis, analysis_id, populate_existing=True)
        snap = db.get(RepositorySnapshot, snapshot_id)
        assert analysis is not None and snap is not None
        if analysis.project_id != ctx.project_id or snap.project_id != ctx.project_id:
            raise TaskFailure("SNAPSHOT_MISSING", "Snapshot not found for this project.", retryable=False)
        if self.step in (analysis.steps or {}):
            db.rollback()
            return TaskOutcome.succeeded(
                snapshot_id=snapshot_id, analysis_id=analysis_id, artifact_id=analysis.steps[self.step], cached=True
            )
        inputs = {k: self._load(db, v) for k, v in (analysis.steps or {}).items() if k in self.needs}
        files = [
            {
                "path": f.path,
                "sha256": f.sha256,
                "size_bytes": f.size_bytes,
                "language": f.language,
                "category": f.category,
                "line_count": f.line_count,
                "content_status": f.content_status,
            }
            for f in db.execute(
                select(SnapshotFile).where(SnapshotFile.snapshot_id == snapshot_id).order_by(SnapshotFile.path)
            ).scalars()
        ]
        snap_view = snapshot_view(snap)
        db.rollback()
        ctx.raise_if_cancelled()
        blobs = service.BlobStore(ctx.organization_id, ctx.project_id)
        try:
            payload, extra = self.compute(ctx, snap_view, files, inputs, blobs)
        except service.ImportFailure as exc:
            raise TaskFailure(exc.code, exc.message, retryable=False) from None
        ctx.raise_if_cancelled()
        data = canonical_bytes(payload) if self.json_output else service.encode(payload)
        if self.json_output and len(data) > get_settings().pi_max_report_bytes:
            raise TaskFailure("REPORT_TOO_LARGE", f"The {self.step} report exceeds the size limit.", retryable=False)

        def write(session: Session) -> str:
            row = artifacts.register(
                session,
                organization_id=ctx.organization_id,
                project_id=ctx.project_id,
                artifact_type=f"repository_{self.step}",
                name=f"repository-{self.step}-{snapshot_id[:8]}" + (".json" if self.json_output else ".json.gz"),
                data=data,
                media_type="application/json" if self.json_output else "application/gzip",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                attempt_number=ctx.attempt_number,
                metadata={"snapshot_id": snapshot_id, "analyzer_version": ANALYZER_VERSION, "step": self.step},
                created_by=ctx.created_by,
            )
            a = session.get(ProjectAnalysis, analysis_id, populate_existing=True)
            assert a is not None
            self.persist(session, a, payload, extra)
            a.steps = {**(a.steps or {}), self.step: row.id}
            a.updated_at = datetime.now(UTC)
            return row.id

        artifact_id = _fenced(ctx, self.session_factory, write)
        return TaskOutcome.succeeded(
            snapshot_id=snapshot_id, analysis_id=analysis_id, artifact_id=artifact_id, cached=False
        )

    needs: tuple[str, ...] = ()

    def compute(
        self,
        ctx: TaskContext,
        snap: dict[str, Any],
        files: list[dict[str, Any]],
        inputs: dict[str, Any],
        blobs: service.BlobStore,
    ) -> tuple[Any, dict[str, Any]]:
        raise NotImplementedError

    def persist(self, session: Session, analysis: ProjectAnalysis, payload: Any, extra: dict[str, Any]) -> None:
        return None

    def _load(self, db: Session, artifact_id: str) -> Any:
        row = db.get(Artifact, artifact_id)
        if row is None:
            raise TaskFailure("STEP_OUTPUT_MISSING", "A previous step's output is missing.", retryable=False)
        try:
            data = artifacts.read(db, row).data
        except artifacts.ArtifactIntegrityError:
            raise TaskFailure(
                "STEP_OUTPUT_INTEGRITY_FAILED", "A previous step's output failed verification.", retryable=False
            ) from None
        return json.loads(data) if row.media_type == "application/json" else service.decode(data)

    def _analysis(self, ctx: TaskContext, snapshot_id: str) -> str:
        def write(session: Session) -> str:
            row = session.execute(
                select(ProjectAnalysis).where(
                    ProjectAnalysis.snapshot_id == snapshot_id, ProjectAnalysis.analyzer_version == ANALYZER_VERSION
                )
            ).scalar_one_or_none()
            if row is None:
                row = ProjectAnalysis(
                    snapshot_id=snapshot_id,
                    project_id=ctx.project_id,
                    organization_id=ctx.organization_id,
                    analyzer_version=ANALYZER_VERSION,
                    status="running",
                    steps={},
                    stats={},
                    run_id=ctx.run_id,
                )
                session.add(row)
                session.flush()
            return row.id

        try:
            return _fenced(ctx, self.session_factory, write)
        except IntegrityError:
            return _fenced(ctx, self.session_factory, write)  # created concurrently: read it


class InventoryStep(StepHandler):
    task_type, step = "project_intel.inventory", "inventory"

    def compute(self, ctx, snap, files, inputs, blobs):
        by_lang: dict[str, int] = {}
        by_cat: dict[str, int] = {}
        for f in files:
            by_lang[f["language"]] = by_lang.get(f["language"], 0) + 1
            by_cat[f["category"]] = by_cat.get(f["category"], 0) + 1
        return {
            "schema": "buildsphere.repository-inventory/1",
            "snapshot": snap,
            "files": files,
            "by_language": dict(sorted(by_lang.items())),
            "by_category": dict(sorted(by_cat.items())),
        }, {}


class StaticStep(StepHandler):
    task_type, step, json_output = "project_intel.static", "static", False

    def compute(self, ctx, snap, files, inputs, blobs):
        previous = None
        with self.session_factory() as db:
            prior = db.scalar(
                select(ProjectAnalysis)
                .where(
                    ProjectAnalysis.project_id == ctx.project_id,
                    ProjectAnalysis.organization_id == ctx.organization_id,
                    ProjectAnalysis.snapshot_id != snap["id"],
                    ProjectAnalysis.analyzer_version == ANALYZER_VERSION,
                    ProjectAnalysis.status == "ready",
                )
                .order_by(ProjectAnalysis.completed_at.desc(), ProjectAnalysis.id.desc())
                .limit(1)
            )
            source = db.get(Artifact, prior.steps["static"]) if prior and prior.steps.get("static") else None
            if (
                source is not None
                and prior is not None
                and source.project_id == ctx.project_id
                and source.organization_id == ctx.organization_id
                and source.artifact_type == "repository_static"
                and source.metadata_json.get("snapshot_id") == prior.snapshot_id
                and source.metadata_json.get("analyzer_version") == ANALYZER_VERSION
            ):
                try:
                    previous = self._load(db, source.id)
                except TaskFailure:
                    pass  # Cache is optional; rebuild from the verified source blobs.
        metrics = {"parsed_files": 0, "reused_files": 0}
        return service.static_analysis(files, blobs, _check(ctx), previous=previous, metrics=metrics), metrics

    def persist(self, session, analysis, payload, extra):
        analysis.stats = {**analysis.stats, "incremental_static": extra}


class DependenciesStep(StepHandler):
    task_type, step = "project_intel.dependencies", "dependencies"

    def compute(self, ctx, snap, files, inputs, blobs):
        manifests = service.dependency_analysis(files, blobs)
        return {
            "schema": "buildsphere.dependency-report/1",
            "snapshot": snap,
            "manifests": manifests,
            "note": "Declared dependencies; nothing was installed. No vulnerability verdicts.",
        }, {}


class ApiDbStep(StepHandler):
    task_type, step, needs = "project_intel.api_db", "api_db", ("static",)

    def compute(self, ctx, snap, files, inputs, blobs):
        return {
            "schema": "buildsphere.api-database-map/1",
            "snapshot": snap,
            **service.api_and_database(inputs["static"]),
            "note": "Statically declared routes and schema; runtime behaviour is not verified and no "
            "database was contacted.",
        }, {}


class ArchitectureStep(StepHandler):
    task_type, step, needs = "project_intel.architecture", "architecture", ("static", "dependencies")

    def compute(self, ctx, snap, files, inputs, blobs):
        report = architecture.build_report(snap, files, inputs["static"], inputs["dependencies"]["manifests"])
        return report, {}


class RisksStep(StepHandler):
    task_type, step, needs = "project_intel.risks", "risks", ("static", "dependencies", "architecture")

    def compute(self, ctx, snap, files, inputs, blobs):
        findings = risks.analyze(
            inputs["static"],
            service.text_files(files, blobs),
            inputs["dependencies"]["manifests"],
            inputs["architecture"],
            files,
        )
        return {
            "schema": "buildsphere.findings/1",
            "snapshot": snap,
            "findings": findings,
            "note": "Static indicators only; not a security audit and not confirmed vulnerabilities. "
            "Secret-like values are redacted.",
        }, {}

    def persist(self, session, analysis, payload, extra):
        session.query(Finding).filter(Finding.analysis_id == analysis.id).delete()
        session.bulk_insert_mappings(
            Finding.__mapper__,
            [
                {
                    "analysis_id": analysis.id,
                    **{
                        k: f[k]
                        for k in (
                            "finding_id",
                            "rule",
                            "category",
                            "severity",
                            "confidence",
                            "title",
                            "description",
                            "recommendation",
                            "evidence",
                        )
                    },
                }
                for f in payload["findings"]
            ],
        )


class GraphStep(StepHandler):
    task_type, step, needs = "project_intel.graph", "graph", ("static", "dependencies", "architecture")

    def compute(self, ctx, snap, files, inputs, blobs):
        s = get_settings()
        g = graph.build(
            snap,
            files,
            inputs["static"],
            inputs["dependencies"]["manifests"],
            inputs["architecture"],
            max_nodes=s.pi_max_graph_nodes,
            max_edges=s.pi_max_graph_edges,
        )
        return {"schema": "buildsphere.project-xray/1", "snapshot": snap, "statistics": graph.statistics(g)}, {
            "graph": g
        }

    def persist(self, session, analysis, payload, extra):
        graph.store(session, analysis.id, extra["graph"])
        analysis.stats = {**(analysis.stats or {}), "graph": payload["statistics"]}


class ReportStep(StepHandler):
    task_type, step, needs = "project_intel.report", "report", ("architecture", "dependencies", "risks", "graph")

    def compute(self, ctx, snap, files, inputs, blobs):
        generated = docs.generate(
            snap,
            inputs["architecture"],
            inputs["dependencies"]["manifests"],
            inputs["risks"]["findings"],
            inputs["graph"]["statistics"],
        )
        return {"schema": "buildsphere.repository-docs/1", "snapshot": snap, "documents": sorted(generated)}, {
            "docs": generated,
            "ctx": ctx,
            "snap": snap,
        }

    def persist(self, session, analysis, payload, extra):
        ctx = extra["ctx"]
        doc_ids = {}
        for name, markdown in sorted(extra["docs"].items()):
            row = artifacts.register(
                session,
                organization_id=ctx.organization_id,
                project_id=ctx.project_id,
                artifact_type="repository_doc",
                name=f"repository-doc-{name}-{extra['snap']['id'][:8]}.md",
                data=markdown.encode("utf-8"),
                media_type="text/markdown",
                run_id=ctx.run_id,
                task_id=ctx.task_id,
                attempt_number=ctx.attempt_number,
                metadata={"snapshot_id": extra["snap"]["id"], "doc": name, "analyzer_version": ANALYZER_VERSION},
                created_by=ctx.created_by,
            )
            doc_ids[name] = row.id
        findings = session.query(Finding).filter(Finding.analysis_id == analysis.id).all()
        severities: dict[str, int] = {}
        for f in findings:
            severities[f.severity] = severities.get(f.severity, 0) + 1
        analysis.stats = {**(analysis.stats or {}), "docs": doc_ids, "findings_by_severity": severities}
        analysis.status, analysis.completed_at = "ready", datetime.now(UTC)


STEP_HANDLERS = (
    InventoryStep,
    StaticStep,
    DependenciesStep,
    ApiDbStep,
    ArchitectureStep,
    RisksStep,
    GraphStep,
    ReportStep,
)


def register(
    registry: Any, session_factory: Callable[[], Session], github_factory: Callable[[], GitHubClient] | None = None
) -> None:
    registry.register_handler(ImportHandler(session_factory, github_factory))
    for handler in STEP_HANDLERS:
        registry.register_handler(handler(session_factory))
    registry.register_workflow(repository_analysis_workflow())
