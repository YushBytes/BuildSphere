"""
BuildSphere Intelligence services.

Workflow (each step persists an immutable, versioned artifact that records
what it was derived from):

  idea (revisioned) -> requirements -> clarifications <-> answers / dismissals
                    -> srs / feasibility / technology -> architecture
                    -> specification snapshot (canonical hash) -> approval

Freshness and readiness are computed from persisted revisions only
(freshness.py, validation.py, contracts/readiness.py).

Transaction handling: inputs are read and the read transaction is ended
(commit) BEFORE any LLM call, so no database transaction or pooled
connection is held while waiting on the provider; results are written and
committed afterwards together with their audit record.

Idempotent re-execution: generation methods accept the producing Boom
`task_id`; if an earlier attempt of the same task already committed its
artifact, that artifact is returned instead of calling the provider again.
"""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.config import get_settings
from src.llm import LLMClient, get_provider
from src.llm.metering import MeteredLLMClient, UsageMeter
from src.llm.retry import RetryPolicy
from src.platform.models import Project, User
from src.platform.services import audit

from . import ambiguity, mermaid, prompts, provenance, repository, srs
from .contracts.canonical import CANONICALIZATION, sha256_hex
from .contracts.snapshots import ApprovalRecord, SnapshotRecord
from .contracts.v1 import (
    SCHEMA_VERSION,
    ArchitectureDocument,
    ArchitectureSpec,
    ArtifactRef,
    ClarificationRecord,
    ClarificationSuggestion,
    ClarificationSuggestions,
    FeasibilityReport,
    IdeaInput,
    ProjectRef,
    ProjectSpecification,
    RequirementSet,
    SourceIdea,
    SrsDocument,
    SrsNarrative,
    TechnologyStack,
)
from .engine import GenerationResult, generate_structured
from .errors import (
    ArtifactNotFound,
    InvalidResolution,
    PreconditionFailed,
    SnapshotRejected,
    VersionConflict,
)
from .freshness import ArtifactVersion, Freshness, evaluate
from .models import ClarificationQuestion, IdeaRevision, IntelligenceArtifact, SpecificationApproval
from .validation import validate

logger = logging.getLogger("buildsphere.intelligence")

ARTIFACT_KINDS = (
    "requirements",
    "clarification_round",
    "srs",
    "feasibility",
    "technology",
    "architecture",
    "specification",
)
SPEC_KINDS = ("requirements", "srs", "feasibility", "technology", "architecture")
RULE_CATEGORIES = {"target_users", "authentication", "payments", "data_retention", "deployment", "scale"}
MAX_NEW_QUESTIONS_PER_ROUND = 10
MIN_ASSUMPTION_LENGTH = 10


def content_hash(content: dict) -> str:
    return sha256_hex(content)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def to_record(q: ClarificationQuestion) -> ClarificationRecord:
    return ClarificationRecord(
        id=q.key,
        category=q.category,
        question=q.question,
        reason=q.reason,
        priority=q.priority,
        blocks_architecture=q.blocks_architecture,
        related_requirement_ids=list(q.related_requirement_ids or []),
        source=q.source,
        status=q.status,
        answer=q.latest_answer,
        dismissal_reason=q.dismissal_reason,
        assumption=q.latest_assumption,
    )


class IntelligenceService:
    def __init__(
        self,
        db: Session,
        *,
        llm_factory: Callable[[], LLMClient] = get_provider,
        meter_factory: Callable[[Project, User | None], UsageMeter] | None = None,
        retry_policy: RetryPolicy | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.db = db
        self._llm_factory = llm_factory
        self._meter_factory = meter_factory or _ledger_meter
        self._retry_policy = retry_policy
        self._now = now

    # ── Module A: idea intake ──────────────────────────────────────────────

    def submit_idea(self, project: Project, idea: IdeaInput, actor: User) -> tuple[IdeaRevision, bool]:
        """Stores a new idea revision. Resubmitting identical content returns the latest revision unchanged."""
        content = idea.model_dump(mode="json")
        latest = repository.latest_idea(self.db, project.id)
        if latest is not None and latest.content == content:
            return latest, False
        revision = (latest.revision + 1) if latest else 1
        try:
            row = repository.add_idea(
                self.db, project_id=project.id, revision=revision, content=content, created_by=actor.id
            )
        except IntegrityError:
            self.db.rollback()
            raise VersionConflict("Another idea revision was saved concurrently; retry.") from None
        audit.record(
            self.db,
            action="intelligence.idea.revised",
            resource_type="intelligence_idea",
            resource_id=row.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id,
            metadata={"revision": revision},
        )
        self.db.commit()
        self.db.refresh(row)
        return row, True

    def latest_idea(self, project: Project) -> IdeaRevision:
        row = repository.latest_idea(self.db, project.id)
        if row is None:
            raise ArtifactNotFound("No idea has been submitted for this project.")
        return row

    def list_ideas(self, project: Project, *, limit: int, offset: int):
        return repository.list_ideas(self.db, project.id, limit=limit, offset=offset)

    def _idea(self, project: Project) -> tuple[IdeaRevision, IdeaInput]:
        row = repository.latest_idea(self.db, project.id)
        if row is None:
            raise PreconditionFailed("Submit a project idea first.")
        return row, IdeaInput.model_validate(row.content)

    # ── Shared helpers ─────────────────────────────────────────────────────

    def clarification_revision(self, project: Project) -> int:
        """Count of every clarification resolution (answers and dismissals); only ever grows."""
        return repository.count_resolutions(self.db, project.id)

    def _requirements(self, project: Project) -> tuple[IntelligenceArtifact, RequirementSet]:
        row = repository.latest_artifact(self.db, project.id, "requirements")
        if row is None:
            raise PreconditionFailed("Generate requirements first.")
        return row, RequirementSet.model_validate(row.content)

    def _records(self, project: Project) -> list[ClarificationRecord]:
        return [to_record(q) for q in repository.list_questions(self.db, project.id)]

    def _client(self, project: Project, actor: User | None, llm: LLMClient | None) -> LLMClient:
        """
        Every provider attempt is metered (ADR-008). A caller-supplied client is
        used as-is only when it is already a MeteredLLMClient (Boom tasks pass one
        scoped to the run and task); anything else is wrapped here — there is no
        unmetered path.
        """
        if isinstance(llm, MeteredLLMClient):
            return llm
        return MeteredLLMClient(
            llm or self._llm_factory(),
            self._meter_factory(project, actor),
            retry_policy=self._retry_policy or RetryPolicy(max_attempts=get_settings().llm_max_attempts),
        )

    def _reused(self, project: Project, kind: str, task_id: str | None) -> IntelligenceArtifact | None:
        if task_id is None:
            return None
        return repository.artifact_by_producer(self.db, project.id, kind, task_id)

    def _store(
        self,
        project: Project,
        *,
        kind: str,
        content: dict,
        idea_revision: int,
        based_on: dict[str, int],
        generated_by: str,
        meta: dict,
        actor: User | None,
        task_id: str | None = None,
    ) -> IntelligenceArtifact:
        version = repository.next_artifact_version(self.db, project.id, kind)
        try:
            row = repository.add_artifact(
                self.db,
                project_id=project.id,
                kind=kind,
                version=version,
                schema_version=SCHEMA_VERSION,
                idea_revision=idea_revision,
                based_on=based_on,
                content=content,
                content_sha256=content_hash(content),
                generated_by=generated_by,
                meta={**meta, "canonicalization": CANONICALIZATION},
                created_by=actor.id if actor else None,
                producer_task_id=task_id,
            )
        except IntegrityError:
            self.db.rollback()
            raise VersionConflict(f"Another {kind} version was created concurrently; retry.") from None
        audit.record(
            self.db,
            action=f"intelligence.{kind}.created",
            resource_type="intelligence_artifact",
            resource_id=row.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id if actor else None,
            metadata={"kind": kind, "version": version, "generated_by": generated_by},
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    @staticmethod
    def _llm_meta(result: GenerationResult, warnings: list[str] | None = None) -> dict:
        return {
            "provider": result.provider,
            "model": result.model,
            "usage": result.usage,
            "attempts": result.attempts,
            "warnings": list(warnings or []),
        }

    # ── Freshness ──────────────────────────────────────────────────────────

    def freshness(self, project: Project) -> dict[str, Freshness | None]:
        idea_row = repository.latest_idea(self.db, project.id)
        latest: dict[str, ArtifactVersion | None] = {}
        for kind in SPEC_KINDS:
            row = repository.latest_artifact(self.db, project.id, kind)
            latest[kind] = ArtifactVersion(row.version, dict(row.based_on or {})) if row else None
        return evaluate(
            idea_revision=idea_row.revision if idea_row else None,
            clarification_revision=self.clarification_revision(project),
            latest=latest,
        )

    def is_fresh(self, project: Project, kind: str) -> bool:
        state = self.freshness(project).get(kind)
        return state is not None and state.fresh

    # ── Module B: requirements ─────────────────────────────────────────────

    def generate_requirements(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> IntelligenceArtifact:
        if (reused := self._reused(project, "requirements", task_id)) is not None:
            return reused
        idea_row, idea = self._idea(project)
        records = self._records(project)
        clar_rev = self.clarification_revision(project)
        self.db.commit()  # end the read transaction before the provider call

        result = generate_structured(
            self._client(project, actor, llm),
            task="requirements",
            model_cls=RequirementSet,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.requirements_prompt(idea, records),
        )
        rs, warnings = provenance.verify_requirement_set(result.value, idea, records)
        return self._store(
            project,
            kind="requirements",
            content=rs.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"idea": idea_row.revision, "clarifications": clar_rev},
            generated_by="llm",
            meta=self._llm_meta(result, warnings),
            actor=actor,
            task_id=task_id,
        )

    def save_requirements(self, project: Project, rs: RequirementSet, actor: User) -> IntelligenceArtifact:
        """A user-edited requirement set becomes a new version; explicit items are recorded as user-asserted."""
        idea_row, _ = self._idea(project)
        previous = repository.latest_artifact(self.db, project.id, "requirements")
        based_on = {"idea": idea_row.revision, "clarifications": self.clarification_revision(project)}
        if previous is not None:
            based_on["requirements"] = previous.version
        return self._store(
            project,
            kind="requirements",
            content=provenance.mark_user_asserted(rs).model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on=based_on,
            generated_by="user",
            meta={"warnings": []},
            actor=actor,
        )

    # ── Module C: clarification ────────────────────────────────────────────

    def generate_clarifications(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> list[ClarificationQuestion]:
        if (reused := self._reused(project, "clarification_round", task_id)) is not None:
            return [self._question(project, key) for key in reused.content.get("question_ids", [])]
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        existing = repository.list_questions(self.db, project.id)
        asked = [q.question for q in existing]
        answered = [t for q in existing for t in (q.latest_answer, q.latest_assumption) if t]
        existing_categories = {q.category for q in existing}
        self.db.commit()

        req_ids = rs.requirement_ids()

        def check(suggestions: ClarificationSuggestions) -> list[str]:
            issues = []
            for i, s in enumerate(suggestions.questions):
                unknown = sorted(set(s.related_requirement_ids) - req_ids)
                if unknown:
                    issues.append(f"questions.{i}.related_requirement_ids: unknown ids {', '.join(unknown)}")
            return issues

        result = generate_structured(
            self._client(project, actor, llm),
            task="clarifications",
            model_cls=ClarificationSuggestions,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.clarification_prompt(idea, rs, asked),
            domain_check=check,
        )

        seen_text = {_normalize(t) for t in asked}
        candidates: list[tuple[str, ClarificationSuggestion]] = [
            ("rule", s) for s in ambiguity.detect(idea, rs, answered)
        ]
        candidates += [("llm", s) for s in result.value.questions]
        new: list[tuple[str, ClarificationSuggestion]] = []
        for source, s in candidates:
            if _normalize(s.question) in seen_text:
                continue
            if s.category in RULE_CATEGORIES and s.category in existing_categories:
                continue
            seen_text.add(_normalize(s.question))
            if s.category in RULE_CATEGORIES:
                existing_categories.add(s.category)
            new.append((source, s))
        new = new[:MAX_NEW_QUESTIONS_PER_ROUND]

        start = repository.count_questions(self.db, project.id)
        created = []
        try:
            for offset, (source, s) in enumerate(new, 1):
                created.append(
                    repository.add_question(
                        self.db,
                        project_id=project.id,
                        key=f"Q-{start + offset:03d}",
                        category=s.category,
                        question=s.question,
                        reason=s.reason,
                        priority=s.priority,
                        blocks_architecture=s.blocks_architecture,
                        related_requirement_ids=list(s.related_requirement_ids),
                        source=source,
                        status="open",
                        requirements_version=req_row.version,
                    )
                )
        except IntegrityError:
            self.db.rollback()
            raise VersionConflict("Clarifications were generated concurrently; retry.") from None
        self._store(
            project,
            kind="clarification_round",
            content={
                "question_ids": [q.key for q in created],
                "rule_questions": sum(1 for s, _ in new if s == "rule"),
                "llm_questions": sum(1 for s, _ in new if s == "llm"),
            },
            idea_revision=idea_row.revision,
            based_on={"requirements": req_row.version},
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
            task_id=task_id,
        )
        return [self._question(project, q.key) for q in created]

    def clarification_round_current(self, project: Project) -> bool:
        """True if a clarification round already ran against the latest requirements version."""
        req = repository.latest_artifact(self.db, project.id, "requirements")
        rnd = repository.latest_artifact(self.db, project.id, "clarification_round")
        return req is not None and rnd is not None and rnd.based_on.get("requirements") == req.version

    def list_clarifications(self, project: Project, status: str | None = None) -> list[ClarificationQuestion]:
        return repository.list_questions(self.db, project.id, status=status)

    def _question(self, project: Project, key: str) -> ClarificationQuestion:
        q = repository.get_question(self.db, project.id, key)
        if q is None:
            raise ArtifactNotFound(f"Clarification {key} not found.")
        return q

    def answer_clarifications(
        self, project: Project, answers: list[tuple[str, str]], actor: User
    ) -> list[ClarificationQuestion]:
        questions = [self._question(project, key) for key, _ in answers]  # validate all before writing any
        for q, (_, text) in zip(questions, answers, strict=True):
            repository.add_answer(self.db, q, kind="answer", answer=text, answered_by=actor.id)
            q.status, q.dismissal_reason = "answered", None
        audit.record(
            self.db,
            action="intelligence.clarifications.answered",
            resource_type="intelligence_clarification",
            resource_id=questions[0].id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id,
            metadata={"question_ids": [q.key for q in questions]},
        )
        self.db.commit()
        return [self._question(project, q.key) for q in questions]

    def dismiss_clarification(
        self, project: Project, key: str, reason: str | None, actor: User, *, assumption: str | None = None
    ) -> ClarificationQuestion:
        """
        Dismissing a question that blocks architecture requires an explicit,
        recorded assumption (the resolution the specification will rely on).
        """
        q = self._question(project, key)
        assumption = (assumption or "").strip() or None
        if q.blocks_architecture and (assumption is None or len(assumption) < MIN_ASSUMPTION_LENGTH):
            raise InvalidResolution(
                f"{key} blocks architecture decisions; dismissing it requires an assumption of at least "
                f"{MIN_ASSUMPTION_LENGTH} characters describing how it is resolved."
            )
        record_text = assumption or reason or "Dismissed without further detail."
        repository.add_answer(self.db, q, kind="dismissal", answer=record_text, answered_by=actor.id)
        q.status, q.dismissal_reason = "dismissed", reason
        audit.record(
            self.db,
            action="intelligence.clarification.dismissed",
            resource_type="intelligence_clarification",
            resource_id=q.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id,
            metadata={"question_id": key, "with_assumption": assumption is not None},
        )
        self.db.commit()
        return self._question(project, key)

    # ── Modules D-G: derived artifacts ─────────────────────────────────────

    @staticmethod
    def _ref_check(known: set) -> Callable:
        def check(doc) -> list[str]:
            unknown = sorted(doc.referenced_requirement_ids() - known)
            return [f"references unknown requirement ids: {', '.join(unknown)}"] if unknown else []

        return check

    def generate_srs(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> IntelligenceArtifact:
        if (reused := self._reused(project, "srs", task_id)) is not None:
            return reused
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        records = self._records(project)
        self.db.commit()

        result = generate_structured(
            self._client(project, actor, llm),
            task="srs",
            model_cls=SrsNarrative,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.srs_prompt(idea, rs, records),
            domain_check=lambda n: srs.check_narrative(n, rs),
        )
        document = srs.assemble(idea, rs, result.value, records)
        return self._store(
            project,
            kind="srs",
            content=document.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"requirements": req_row.version},
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
            task_id=task_id,
        )

    def _generate_simple(self, project, actor, *, kind, model_cls, prompt_fn, llm, task_id) -> IntelligenceArtifact:
        if (reused := self._reused(project, kind, task_id)) is not None:
            return reused
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        self.db.commit()
        result = generate_structured(
            self._client(project, actor, llm),
            task=kind,
            model_cls=model_cls,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompt_fn(idea, rs),
            domain_check=self._ref_check(rs.requirement_ids()),
        )
        return self._store(
            project,
            kind=kind,
            content=result.value.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"requirements": req_row.version},
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
            task_id=task_id,
        )

    def generate_feasibility(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> IntelligenceArtifact:
        return self._generate_simple(
            project,
            actor,
            kind="feasibility",
            model_cls=FeasibilityReport,
            prompt_fn=prompts.feasibility_prompt,
            llm=llm,
            task_id=task_id,
        )

    def generate_technology(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> IntelligenceArtifact:
        return self._generate_simple(
            project,
            actor,
            kind="technology",
            model_cls=TechnologyStack,
            prompt_fn=prompts.technology_prompt,
            llm=llm,
            task_id=task_id,
        )

    def generate_architecture(
        self, project: Project, actor: User | None, *, llm: LLMClient | None = None, task_id: str | None = None
    ) -> IntelligenceArtifact:
        if (reused := self._reused(project, "architecture", task_id)) is not None:
            return reused
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        based_on = {"requirements": req_row.version}
        stack = None
        tech_row = repository.latest_artifact(self.db, project.id, "technology")
        if tech_row is not None and tech_row.based_on.get("requirements") == req_row.version:
            stack = TechnologyStack.model_validate(tech_row.content)
            based_on["technology"] = tech_row.version
        self.db.commit()

        result = generate_structured(
            self._client(project, actor, llm),
            task="architecture",
            model_cls=ArchitectureSpec,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.architecture_prompt(idea, rs, stack),
            domain_check=self._ref_check(rs.requirement_ids()),
        )
        document = ArchitectureDocument(
            spec=result.value, component_diagram_mermaid=mermaid.component_diagram(result.value)
        )
        return self._store(
            project,
            kind="architecture",
            content=document.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on=based_on,
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
            task_id=task_id,
        )

    # ── Artifact access ────────────────────────────────────────────────────

    def latest_artifact(self, project: Project, kind: str) -> IntelligenceArtifact:
        row = repository.latest_artifact(self.db, project.id, kind)
        if row is None:
            raise ArtifactNotFound(f"No {kind} artifact exists for this project.")
        return row

    def artifact_version(self, project: Project, kind: str, version: int) -> IntelligenceArtifact:
        row = repository.get_artifact(self.db, project.id, kind, version)
        if row is None:
            raise ArtifactNotFound(f"{kind} version {version} not found.")
        return row

    def list_artifact_versions(self, project: Project, kind: str, *, limit: int, offset: int):
        return repository.list_artifacts(self.db, project.id, kind, limit=limit, offset=offset)

    def srs_markdown(self, project: Project, version: int) -> str:
        row = self.artifact_version(project, "srs", version)
        return srs.render_markdown(SrsDocument.model_validate(row.content), version=row.version)

    # ── Module H: specification, snapshots and approval ───────────────────

    def build_specification(self, project: Project) -> ProjectSpecification:
        idea_row, idea = self._idea(project)
        latest = {k: repository.latest_artifact(self.db, project.id, k) for k in SPEC_KINDS}
        rs = RequirementSet.model_validate(latest["requirements"].content) if latest["requirements"] else None
        feasibility = FeasibilityReport.model_validate(latest["feasibility"].content) if latest["feasibility"] else None
        technology = TechnologyStack.model_validate(latest["technology"].content) if latest["technology"] else None
        architecture = (
            ArchitectureDocument.model_validate(latest["architecture"].content).spec if latest["architecture"] else None
        )
        records = self._records(project)
        spec = ProjectSpecification(
            generated_at=self._now(),
            project=ProjectRef(project_id=project.id, organization_id=project.organization_id, name=project.name),
            source=SourceIdea(
                revision=idea_row.revision, idea=idea, clarification_revision=self.clarification_revision(project)
            ),
            requirements=rs,
            clarifications=records,
            feasibility=feasibility,
            technology=technology,
            architecture=architecture,
            artifacts=[
                ArtifactRef(
                    kind=row.kind,
                    artifact_id=row.id,
                    version=row.version,
                    schema_version=row.schema_version,
                    content_sha256=row.content_sha256,
                    based_on=dict(row.based_on or {}),
                )
                for row in latest.values()
                if row is not None
            ],
            assumptions=rs.assumptions if rs else [],
            unresolved_questions=[r for r in records if r.status == "open"],
            validation={"status": "valid", "ready_for_planning": True},  # replaced below; never trusted as input
        )
        return spec.model_copy(update={"validation": validate(spec, self.freshness(project))})

    def snapshot_specification(
        self, project: Project, actor: User | None, *, task_id: str | None = None
    ) -> IntelligenceArtifact:
        """Freezes the current specification (whatever its validation says) as an immutable, hashed artifact."""
        if (reused := self._reused(project, "specification", task_id)) is not None:
            return reused
        spec = self.build_specification(project)
        version = repository.next_artifact_version(self.db, project.id, "specification")
        spec = spec.model_copy(update={"specification_version": version})
        based_on: dict[str, int] = {ref.kind: ref.version for ref in spec.artifacts}
        based_on.update(idea=spec.source.revision, clarifications=spec.source.clarification_revision or 0)
        return self._store(
            project,
            kind="specification",
            content=spec.model_dump(mode="json"),
            idea_revision=spec.source.revision,
            based_on=based_on,
            generated_by="system",
            meta={
                "validation_status": spec.validation.status,
                "ready_for_planning": spec.validation.ready_for_planning,
            },
            actor=actor,
            task_id=task_id,
        )

    def verify_snapshot_integrity(self, row: IntelligenceArtifact) -> bool:
        return row.content_sha256 == content_hash(row.content)

    def snapshot_is_current(self, project: Project, row: IntelligenceArtifact) -> bool:
        """The project's idea, clarifications and latest artifacts are exactly those the snapshot captured."""
        idea_row = repository.latest_idea(self.db, project.id)
        current = {k: v.version for k in SPEC_KINDS if (v := repository.latest_artifact(self.db, project.id, k))}
        recorded = {k: row.based_on.get(k) for k in SPEC_KINDS if k in row.based_on}
        return (
            idea_row is not None
            and row.based_on.get("idea") == idea_row.revision
            and row.based_on.get("clarifications", 0) == self.clarification_revision(project)
            and current == recorded
        )

    def decide_specification(
        self, project: Project, version: int, *, decision: str, content_sha256: str, note: str | None, actor: User
    ) -> SpecificationApproval:
        """
        Records an approval or rejection of one exact snapshot. The caller
        must echo the hash of the version they reviewed. Approval requires the
        snapshot to be intact, ready for planning and still current.
        Re-submitting the same decision is idempotent; a different decision
        or hash for an already-decided snapshot is a conflict.
        """
        row = self.artifact_version(project, "specification", version)
        if not self.verify_snapshot_integrity(row):
            raise SnapshotRejected("SNAPSHOT_TAMPERED", "The stored snapshot no longer matches its hash.")
        if content_sha256 != row.content_sha256:
            raise SnapshotRejected("HASH_MISMATCH", "The provided hash does not match this snapshot version.")
        existing = repository.approval_for_snapshot(self.db, row.id)
        if existing is not None:
            if existing.decision == decision and existing.content_sha256 == content_sha256:
                return existing
            raise VersionConflict(f"Snapshot v{version} was already {existing.decision}.")
        if decision == "approved":
            spec = ProjectSpecification.model_validate(row.content)
            if not spec.validation.ready_for_planning:
                raise SnapshotRejected("NOT_READY", "Only a snapshot that is ready for planning can be approved.")
            if not self.snapshot_is_current(project, row):
                raise SnapshotRejected(
                    "STALE_SNAPSHOT", "The project changed after this snapshot; create and review a new snapshot."
                )
        try:
            approval = repository.add_approval(
                self.db,
                project_id=project.id,
                snapshot_id=row.id,
                snapshot_version=row.version,
                content_sha256=row.content_sha256,
                canonicalization=(row.meta or {}).get("canonicalization", CANONICALIZATION),
                decision=decision,
                note=note,
                decided_by=actor.id,
            )
        except IntegrityError:
            self.db.rollback()
            raise VersionConflict("This snapshot was decided concurrently; reload it.") from None
        audit.record(
            self.db,
            action=f"intelligence.specification.{decision}",
            resource_type="intelligence_specification",
            resource_id=row.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id,
            metadata={"version": version, "content_sha256": row.content_sha256},
        )
        self.db.commit()
        self.db.refresh(approval)
        return approval

    def approval_for(self, row: IntelligenceArtifact) -> SpecificationApproval | None:
        return repository.approval_for_snapshot(self.db, row.id)

    # ── SnapshotSource (consumed by Boom through the contract port) ───────

    def snapshot_source(self, project: Project) -> "ProjectSnapshotSource":
        return ProjectSnapshotSource(self, project)

    def overview(self, project: Project) -> dict:
        idea_row = repository.latest_idea(self.db, project.id)
        fresh = self.freshness(project)
        artifacts: dict[str, dict | None] = {}
        for kind in (*SPEC_KINDS, "specification"):
            row = repository.latest_artifact(self.db, project.id, kind)
            if row is None:
                artifacts[kind] = None
                continue
            state = fresh.get(kind)
            entry: dict = {
                "version": row.version,
                "created_at": row.created_at,
                "generated_by": row.generated_by,
                "stale": bool(state is not None and not state.fresh),
                "stale_reasons": list(state.reasons) if state else [],
            }
            if kind == "specification":
                approval = repository.approval_for_snapshot(self.db, row.id)
                entry.update(
                    stale=not self.snapshot_is_current(project, row),
                    ready_for_planning=bool((row.meta or {}).get("ready_for_planning")),
                    decision=approval.decision if approval else None,
                )
            artifacts[kind] = entry
        questions = repository.list_questions(self.db, project.id)
        return {
            "idea_revision": idea_row.revision if idea_row else None,
            "clarification_revision": self.clarification_revision(project),
            "artifacts": artifacts,
            "clarifications": {
                "open": sum(1 for q in questions if q.status == "open"),
                "open_blocking": sum(1 for q in questions if q.status == "open" and q.blocks_architecture),
                "answered": sum(1 for q in questions if q.status == "answered"),
                "dismissed": sum(1 for q in questions if q.status == "dismissed"),
            },
        }


class ProjectSnapshotSource:
    """Implements contracts.snapshots.SnapshotSource for one project."""

    def __init__(self, service: IntelligenceService, project: Project):
        self._svc, self._project = service, project

    def get_snapshot(self, project_id: str, version: int) -> SnapshotRecord | None:
        if project_id != self._project.id:
            return None
        row = repository.get_artifact(self._svc.db, project_id, "specification", version)
        if row is None:
            return None
        return SnapshotRecord(
            snapshot_id=row.id,
            project_id=row.project_id,
            organization_id=self._project.organization_id,
            version=row.version,
            content=row.content,
            content_sha256=row.content_sha256,
            canonicalization=(row.meta or {}).get("canonicalization", CANONICALIZATION),
            created_at=row.created_at,
        )

    def get_approval(self, snapshot_id: str) -> ApprovalRecord | None:
        a = repository.approval_for_snapshot(self._svc.db, snapshot_id)
        if a is None:
            return None
        return ApprovalRecord(
            approval_id=a.id,
            snapshot_id=a.snapshot_id,
            snapshot_version=a.snapshot_version,
            content_sha256=a.content_sha256,
            canonicalization=a.canonicalization,
            decision=a.decision,
            decided_by=a.decided_by,
            decided_at=a.created_at,
        )

    def is_current(self, record: SnapshotRecord) -> bool:
        row = repository.get_artifact(self._svc.db, self._project.id, "specification", record.version)
        return row is not None and self._svc.snapshot_is_current(self._project, row)


def project_assistance_client(project: Project, actor: User, meter: UsageMeter | None = None) -> MeteredLLMClient:
    """Use the same metered provider boundary for interactive project assistance."""
    return MeteredLLMClient(
        get_provider(),
        meter or _ledger_meter(project, actor),
        retry_policy=RetryPolicy(max_attempts=get_settings().llm_max_attempts),
    )


def _ledger_meter(project: Project, actor: User | None) -> UsageMeter:
    from src.platform.database import get_session_factory
    from src.platform.usage.service import LedgerMeter, UsageScope

    return LedgerMeter(
        get_session_factory(),
        UsageScope(
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id if actor is not None else None,
        ),
    )
