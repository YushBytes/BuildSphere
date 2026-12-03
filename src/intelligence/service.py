"""
BuildSphere Intelligence services.

Workflow (each step persists an immutable, versioned artifact that records
what it was derived from):

  idea (revisioned) -> requirements -> clarifications <-> answers
                    -> srs / feasibility / technology -> architecture
                    -> project specification (validated, snapshot for Boom)

Transaction handling: inputs are read and the read transaction is ended
(commit) BEFORE the LLM call, so no database transaction or pooled
connection is held while waiting on the provider; results are written and
committed afterwards together with their audit record.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.config import get_settings
from src.llm import LLMClient, get_llm_client
from src.platform.models import Project, User
from src.platform.services import audit

from . import ambiguity, mermaid, prompts, repository, srs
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
from .errors import ArtifactNotFound, GenerationLimitExceeded, PreconditionFailed, VersionConflict
from .models import ClarificationQuestion, IdeaRevision, IntelligenceArtifact
from .validation import ArtifactInfo, validate_specification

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
RULE_CATEGORIES = {"target_users", "authentication", "payments", "data_retention", "deployment", "scale"}
MAX_NEW_QUESTIONS_PER_ROUND = 10


def content_hash(content: dict) -> str:
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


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
    )


class IntelligenceService:
    def __init__(
        self,
        db: Session,
        *,
        llm_factory: Callable[[], LLMClient] = get_llm_client,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.db = db
        self._llm_factory = llm_factory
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

    def _requirements(self, project: Project) -> tuple[IntelligenceArtifact, RequirementSet]:
        row = repository.latest_artifact(self.db, project.id, "requirements")
        if row is None:
            raise PreconditionFailed("Generate requirements first.")
        return row, RequirementSet.model_validate(row.content)

    def _records(self, project: Project) -> list[ClarificationRecord]:
        return [to_record(q) for q in repository.list_questions(self.db, project.id)]

    def _check_budget(self, project: Project) -> None:
        limit = get_settings().intelligence_max_generations_per_hour
        since = self._now() - timedelta(hours=1)
        if repository.count_llm_generations_since(self.db, project.id, since) >= limit:
            raise GenerationLimitExceeded(f"This project reached its limit of {limit} AI generations per hour.")

    def _llm(self) -> LLMClient:
        return self._llm_factory()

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
        actor: User,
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
                meta=meta,
                created_by=actor.id,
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
            user_id=actor.id,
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

    # ── Module B: requirements ─────────────────────────────────────────────

    def _verify_explicit_origins(self, rs: RequirementSet, idea: IdeaInput, records: list[ClarificationRecord]):
        """
        A requirement may claim origin "explicit" only if its source_excerpt
        actually occurs in the user's input (or an answer they gave).
        Unverifiable claims are relabeled "inferred" and reported, so an
        LLM can never present its own inference as a confirmed user need.
        """
        corpus = _normalize(
            json.dumps(idea.model_dump(mode="json"), ensure_ascii=False)
            + " "
            + " ".join(r.answer or "" for r in records)
        )
        warnings, fixed = [], []
        for req in rs.requirements:
            if req.origin == "explicit" and not (req.source_excerpt and _normalize(req.source_excerpt) in corpus):
                warnings.append(f"{req.id}: cited excerpt not found in the user's input; relabeled as inferred")
                req = req.model_copy(
                    update={
                        "origin": "inferred",
                        "rationale": req.rationale
                        or "Relabeled as inferred: the supporting excerpt could not be found in the user's input.",
                    }
                )
            fixed.append(req)
        return RequirementSet.model_validate(
            {**rs.model_dump(), "requirements": [r.model_dump() for r in fixed]}
        ), warnings

    def generate_requirements(self, project: Project, actor: User) -> IntelligenceArtifact:
        idea_row, idea = self._idea(project)
        records = self._records(project)
        self._check_budget(project)
        self.db.commit()  # end the read transaction before the provider call

        result = generate_structured(
            self._llm(),
            task="requirements",
            model_cls=RequirementSet,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.requirements_prompt(idea, records),
        )
        rs, warnings = self._verify_explicit_origins(result.value, idea, records)
        return self._store(
            project,
            kind="requirements",
            content=rs.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"idea": idea_row.revision},
            generated_by="llm",
            meta=self._llm_meta(result, warnings),
            actor=actor,
        )

    def save_requirements(self, project: Project, rs: RequirementSet, actor: User) -> IntelligenceArtifact:
        """A user-edited requirement set becomes a new version. User edits count as user statements."""
        idea_row, _ = self._idea(project)
        previous = repository.latest_artifact(self.db, project.id, "requirements")
        based_on = {"idea": idea_row.revision}
        if previous is not None:
            based_on["requirements"] = previous.version
        return self._store(
            project,
            kind="requirements",
            content=rs.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on=based_on,
            generated_by="user",
            meta={"warnings": []},
            actor=actor,
        )

    # ── Module C: clarification ────────────────────────────────────────────

    def generate_clarifications(self, project: Project, actor: User) -> list[ClarificationQuestion]:
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        existing = repository.list_questions(self.db, project.id)
        asked = [q.question for q in existing]
        answered = [q.latest_answer for q in existing if q.latest_answer]
        existing_categories = {q.category for q in existing}
        self._check_budget(project)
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
            self._llm(),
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
        )
        return [self._question(project, q.key) for q in created]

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
            repository.add_answer(self.db, q, answer=text, answered_by=actor.id)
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
        self, project: Project, key: str, reason: str | None, actor: User
    ) -> ClarificationQuestion:
        q = self._question(project, key)
        q.status, q.dismissal_reason = "dismissed", reason
        audit.record(
            self.db,
            action="intelligence.clarification.dismissed",
            resource_type="intelligence_clarification",
            resource_id=q.id,
            organization_id=project.organization_id,
            project_id=project.id,
            user_id=actor.id,
            metadata={"question_id": key},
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

    def generate_srs(self, project: Project, actor: User) -> IntelligenceArtifact:
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        records = self._records(project)
        self._check_budget(project)
        self.db.commit()

        result = generate_structured(
            self._llm(),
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
        )

    def generate_feasibility(self, project: Project, actor: User) -> IntelligenceArtifact:
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        self._check_budget(project)
        self.db.commit()

        result = generate_structured(
            self._llm(),
            task="feasibility",
            model_cls=FeasibilityReport,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.feasibility_prompt(idea, rs),
            domain_check=self._ref_check(rs.requirement_ids()),
        )
        return self._store(
            project,
            kind="feasibility",
            content=result.value.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"requirements": req_row.version},
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
        )

    def generate_technology(self, project: Project, actor: User) -> IntelligenceArtifact:
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        self._check_budget(project)
        self.db.commit()

        result = generate_structured(
            self._llm(),
            task="technology",
            model_cls=TechnologyStack,
            system_instruction=prompts.SYSTEM_INSTRUCTION,
            prompt=prompts.technology_prompt(idea, rs),
            domain_check=self._ref_check(rs.requirement_ids()),
        )
        return self._store(
            project,
            kind="technology",
            content=result.value.model_dump(mode="json"),
            idea_revision=idea_row.revision,
            based_on={"requirements": req_row.version},
            generated_by="llm",
            meta=self._llm_meta(result),
            actor=actor,
        )

    def generate_architecture(self, project: Project, actor: User) -> IntelligenceArtifact:
        idea_row, idea = self._idea(project)
        req_row, rs = self._requirements(project)
        based_on = {"requirements": req_row.version}
        stack = None
        tech_row = repository.latest_artifact(self.db, project.id, "technology")
        if tech_row is not None and tech_row.based_on.get("requirements") == req_row.version:
            stack = TechnologyStack.model_validate(tech_row.content)
            based_on["technology"] = tech_row.version
        self._check_budget(project)
        self.db.commit()

        result = generate_structured(
            self._llm(),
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

    # ── Module H: project specification ────────────────────────────────────

    def build_specification(self, project: Project) -> ProjectSpecification:
        idea_row, idea = self._idea(project)
        latest = {
            k: repository.latest_artifact(self.db, project.id, k)
            for k in ("requirements", "srs", "feasibility", "technology", "architecture")
        }
        rs = RequirementSet.model_validate(latest["requirements"].content) if latest["requirements"] else None
        feasibility = FeasibilityReport.model_validate(latest["feasibility"].content) if latest["feasibility"] else None
        technology = TechnologyStack.model_validate(latest["technology"].content) if latest["technology"] else None
        architecture = (
            ArchitectureDocument.model_validate(latest["architecture"].content).spec if latest["architecture"] else None
        )
        records = self._records(project)

        validation = validate_specification(
            requirements=rs,
            requirements_version=latest["requirements"].version if latest["requirements"] else None,
            artifacts={
                k: ArtifactInfo(version=row.version, based_on=dict(row.based_on or {}))
                for k, row in latest.items()
                if row is not None and k != "requirements"
            },
            feasibility=feasibility,
            technology=technology,
            architecture=architecture,
            clarifications=records,
        )
        return ProjectSpecification(
            generated_at=self._now(),
            project=ProjectRef(project_id=project.id, organization_id=project.organization_id, name=project.name),
            source=SourceIdea(revision=idea_row.revision, idea=idea),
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
            validation=validation,
        )

    def snapshot_specification(self, project: Project, actor: User) -> IntelligenceArtifact:
        """Freezes the current specification (whatever its validation status) as a versioned artifact."""
        spec = self.build_specification(project)
        version = repository.next_artifact_version(self.db, project.id, "specification")
        spec = spec.model_copy(update={"specification_version": version})
        return self._store(
            project,
            kind="specification",
            content=spec.model_dump(mode="json"),
            idea_revision=spec.source.revision,
            based_on={ref.kind: ref.version for ref in spec.artifacts},
            generated_by="system",
            meta={
                "validation_status": spec.validation.status,
                "ready_for_planning": spec.validation.ready_for_planning,
            },
            actor=actor,
        )

    def overview(self, project: Project) -> dict:
        idea_row = repository.latest_idea(self.db, project.id)
        req_row = repository.latest_artifact(self.db, project.id, "requirements")
        artifacts: dict[str, dict | None] = {}
        for kind in ("requirements", "srs", "feasibility", "technology", "architecture", "specification"):
            row = repository.latest_artifact(self.db, project.id, kind)
            if row is None:
                artifacts[kind] = None
                continue
            stale = (
                kind in ("srs", "feasibility", "technology", "architecture")
                and req_row is not None
                and row.based_on.get("requirements") != req_row.version
            )
            if kind == "requirements" and idea_row is not None:
                stale = row.idea_revision != idea_row.revision
            artifacts[kind] = {
                "version": row.version,
                "created_at": row.created_at,
                "stale": stale,
                "generated_by": row.generated_by,
            }
        questions = repository.list_questions(self.db, project.id)
        return {
            "idea_revision": idea_row.revision if idea_row else None,
            "artifacts": artifacts,
            "clarifications": {
                "open": sum(1 for q in questions if q.status == "open"),
                "open_blocking": sum(1 for q in questions if q.status == "open" and q.blocks_architecture),
                "answered": sum(1 for q in questions if q.status == "answered"),
                "dismissed": sum(1 for q in questions if q.status == "dismissed"),
            },
        }
