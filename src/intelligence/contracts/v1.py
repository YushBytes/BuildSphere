"""
BuildSphere Intelligence contracts, version 1.

These Pydantic models are the single definition of every Intelligence
artifact AND of the machine-readable project specification that Boom Engine
will consume. They are deliberately independent of persistence (SQLAlchemy)
and of Boom internals.

Compatibility rules (see docs/decisions/ADR-005-intelligence-boom-contract.md):
- `SCHEMA_VERSION` is "MAJOR.MINOR". Minor versions only add optional
  fields; consumers ignore unknown fields (extra="ignore"). A breaking change
  bumps MAJOR, and consumers must reject majors they don't support.
- Every model validates its own internal consistency (unique identifiers,
  references to existing identifiers), so an inconsistent artifact cannot be
  constructed — whether it came from an LLM or from a user edit.
"""
from datetime import datetime
from typing import Annotated, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SCHEMA_VERSION = "1.0"
SPECIFICATION_CONTRACT = "buildsphere.project-specification"

# ── Primitive types ────────────────────────────────────────────────────────

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

Priority = Literal["must", "should", "could", "wont"]
Origin = Literal["explicit", "inferred", "recommendation"]
Level = Literal["low", "medium", "high"]


def _id(pattern: str):
    return Annotated[str, StringConstraints(pattern=pattern)]


RequirementId = _id(r"^(FR|NFR|BR|CON)-\d{3,4}$")
RoleId = _id(r"^ROLE-\d{2,3}$")
StoryId = _id(r"^US-\d{3,4}$")
FeatureId = _id(r"^FEAT-\d{3,4}$")
AssumptionId = _id(r"^ASM-\d{3,4}$")
DependencyId = _id(r"^DEP-\d{3,4}$")
RiskId = _id(r"^RISK-\d{3,4}$")
QuestionId = _id(r"^Q-\d{3,4}$")
UseCaseId = _id(r"^UC-\d{3,4}$")
ComponentId = _id(r"^CMP-\d{2,3}$")
FlowId = _id(r"^FLOW-\d{2,3}$")
DecisionId = _id(r"^DEC-\d{2,3}$")


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


def _require_unique(ids: List[str], what: str) -> None:
    seen, dupes = set(), set()
    for i in ids:
        (dupes if i in seen else seen).add(i)
    if dupes:
        raise ValueError(f"duplicate {what} identifier(s): {', '.join(sorted(dupes))}")


def _require_known(refs: List[str], known: set, what: str, owner: str) -> None:
    unknown = sorted({r for r in refs if r not in known})
    if unknown:
        raise ValueError(f"{owner} references unknown {what}: {', '.join(unknown)}")


# ── Module A: idea intake ──────────────────────────────────────────────────

class IdeaInput(ContractModel):
    """A user's raw project idea. Only `title` and `description` are required."""

    title: Name
    description: LongText
    problem_statement: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]] = None
    target_users: List[ShortText] = Field(default_factory=list, max_length=20)
    business_goals: List[ShortText] = Field(default_factory=list, max_length=20)
    desired_features: List[ShortText] = Field(default_factory=list, max_length=50)
    constraints: List[ShortText] = Field(default_factory=list, max_length=30)
    preferred_technologies: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=30
    )
    budget: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]] = None
    timeline: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]] = None


# ── Module B: requirements ─────────────────────────────────────────────────

RequirementType = Literal["functional", "non_functional", "business_rule", "constraint"]
NfrCategory = Literal[
    "performance", "security", "privacy", "reliability", "availability", "scalability",
    "usability", "accessibility", "maintainability", "compliance", "other",
]
_TYPE_PREFIX = {"functional": "FR", "non_functional": "NFR", "business_rule": "BR", "constraint": "CON"}


class Requirement(ContractModel):
    id: RequirementId
    type: RequirementType
    title: Name
    description: Text
    priority: Priority
    origin: Origin
    # For origin="explicit": a verbatim excerpt of the user's input it came from.
    source_excerpt: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]] = None
    # For inferred requirements and recommendations: why it was proposed.
    rationale: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]] = None
    category: Optional[NfrCategory] = None
    acceptance_criteria: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=10
    )
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _consistent(self) -> "Requirement":
        expected = _TYPE_PREFIX[self.type]
        if not self.id.startswith(expected + "-"):
            raise ValueError(f"requirement {self.id} of type {self.type} must use the {expected}- prefix")
        if self.type == "non_functional" and self.category is None:
            raise ValueError(f"non-functional requirement {self.id} needs a category")
        if self.origin != "explicit" and not self.rationale:
            raise ValueError(f"{self.origin} requirement {self.id} needs a rationale")
        return self


class UserRole(ContractModel):
    id: RoleId
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: Text
    origin: Origin


class Feature(ContractModel):
    id: FeatureId
    name: Name
    description: Text
    category: Literal["core", "supporting"]
    origin: Origin
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=50)


class UserStory(ContractModel):
    id: StoryId
    role_id: RoleId
    goal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    benefit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    priority: Priority
    origin: Origin
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)
    acceptance_criteria: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=10
    )


class Assumption(ContractModel):
    id: AssumptionId
    statement: Text
    rationale: Text
    related_requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class Dependency(ContractModel):
    id: DependencyId
    name: Name
    description: Text
    kind: Literal["external_service", "data", "team", "regulatory", "technical", "other"]


class Risk(ContractModel):
    id: RiskId
    description: Text
    likelihood: Level
    impact: Level
    mitigation: Text
    related_requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class RequirementSet(ContractModel):
    summary: Text
    user_roles: List[UserRole] = Field(default_factory=list, max_length=20)
    features: List[Feature] = Field(default_factory=list, max_length=60)
    requirements: List[Requirement] = Field(min_length=1, max_length=150)
    user_stories: List[UserStory] = Field(default_factory=list, max_length=80)
    assumptions: List[Assumption] = Field(default_factory=list, max_length=40)
    dependencies: List[Dependency] = Field(default_factory=list, max_length=40)
    risks: List[Risk] = Field(default_factory=list, max_length=40)

    def requirement_ids(self) -> set:
        return {r.id for r in self.requirements}

    @model_validator(mode="after")
    def _references(self) -> "RequirementSet":
        _require_unique([r.id for r in self.requirements], "requirement")
        _require_unique([r.id for r in self.user_roles], "role")
        _require_unique([f.id for f in self.features], "feature")
        _require_unique([s.id for s in self.user_stories], "user story")
        _require_unique([a.id for a in self.assumptions], "assumption")
        _require_unique([d.id for d in self.dependencies], "dependency")
        _require_unique([r.id for r in self.risks], "risk")
        if not any(r.type == "functional" for r in self.requirements):
            raise ValueError("at least one functional requirement is required")
        for r in self.requirements:
            if r.type == "functional" and not r.acceptance_criteria:
                raise ValueError(f"functional requirement {r.id} needs at least one acceptance criterion")
        req_ids, role_ids = self.requirement_ids(), {r.id for r in self.user_roles}
        for f in self.features:
            _require_known(f.requirement_ids, req_ids, "requirement", f.id)
        for s in self.user_stories:
            _require_known([s.role_id], role_ids, "role", s.id)
            _require_known(s.requirement_ids, req_ids, "requirement", s.id)
        for a in self.assumptions:
            _require_known(a.related_requirement_ids, req_ids, "requirement", a.id)
        for k in self.risks:
            _require_known(k.related_requirement_ids, req_ids, "requirement", k.id)
        return self


# ── Module C: clarification ────────────────────────────────────────────────

ClarificationCategory = Literal[
    "target_users", "authentication", "payments", "data_retention", "deployment", "scale",
    "integrations", "compliance", "scope", "conflict", "other",
]


class ClarificationSuggestion(ContractModel):
    """A question proposed by the LLM (identifiers are assigned on persistence)."""

    category: ClarificationCategory
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    reason: Text
    priority: Level
    blocks_architecture: bool
    related_requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class ClarificationSuggestions(ContractModel):
    questions: List[ClarificationSuggestion] = Field(default_factory=list, max_length=15)


class ClarificationRecord(ContractModel):
    id: QuestionId
    category: ClarificationCategory
    question: str
    reason: str
    priority: Level
    blocks_architecture: bool
    related_requirement_ids: List[str] = Field(default_factory=list)
    source: Literal["rule", "llm"]
    status: Literal["open", "answered", "dismissed"]
    answer: Optional[str] = None
    dismissal_reason: Optional[str] = None


# ── Module D: SRS ──────────────────────────────────────────────────────────

class Scope(ContractModel):
    in_scope: List[ShortText] = Field(default_factory=list, max_length=40)
    out_of_scope: List[ShortText] = Field(default_factory=list, max_length=40)


class Stakeholder(ContractModel):
    name: Name
    interest: Text
    role_ids: List[RoleId] = Field(default_factory=list, max_length=10)


class UseCase(ContractModel):
    id: UseCaseId
    name: Name
    actor_role_id: RoleId
    preconditions: List[ShortText] = Field(default_factory=list, max_length=10)
    main_flow: List[ShortText] = Field(min_length=1, max_length=20)
    alternate_flows: List[ShortText] = Field(default_factory=list, max_length=10)
    requirement_ids: List[RequirementId] = Field(min_length=1, max_length=20)


class DataRequirement(ContractModel):
    entity: Name
    description: Text
    key_attributes: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=30
    )
    sensitivity: Literal["public", "internal", "confidential", "restricted"]
    retention: Optional[ShortText] = None
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class ApiRequirement(ContractModel):
    name: Name
    description: Text
    consumers: List[ShortText] = Field(default_factory=list, max_length=10)
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class IntegrationRequirement(ContractModel):
    system: Name
    purpose: Text
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class SrsNarrative(ContractModel):
    """The parts of the SRS that need authorship; requirement sections are assembled deterministically."""

    project_overview: Text
    problem_statement: Text
    objectives: List[ShortText] = Field(min_length=1, max_length=20)
    scope: Scope
    stakeholders: List[Stakeholder] = Field(default_factory=list, max_length=20)
    use_cases: List[UseCase] = Field(default_factory=list, max_length=40)
    data_requirements: List[DataRequirement] = Field(default_factory=list, max_length=40)
    api_requirements: List[ApiRequirement] = Field(default_factory=list, max_length=40)
    integration_requirements: List[IntegrationRequirement] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _unique(self) -> "SrsNarrative":
        _require_unique([u.id for u in self.use_cases], "use case")
        return self

    def referenced_requirement_ids(self) -> set:
        refs = set()
        for group in (self.use_cases, self.data_requirements, self.api_requirements, self.integration_requirements):
            for item in group:
                refs.update(item.requirement_ids)
        return refs

    def referenced_role_ids(self) -> set:
        return {u.actor_role_id for u in self.use_cases} | {r for s in self.stakeholders for r in s.role_ids}


class AcceptanceCriteriaEntry(ContractModel):
    requirement_id: str
    criteria: List[str]


class OpenQuestion(ContractModel):
    id: str
    question: str
    priority: Level
    blocks_architecture: bool


class SrsDocument(ContractModel):
    """Software Requirements Specification: authored narrative + sections assembled from the requirement set."""

    title: str
    project_overview: str
    problem_statement: str
    objectives: List[str]
    scope: Scope
    stakeholders: List[Stakeholder]
    user_roles: List[UserRole]
    functional_requirements: List[Requirement]
    non_functional_requirements: List[Requirement]
    user_stories: List[UserStory]
    use_cases: List[UseCase]
    business_rules: List[Requirement]
    data_requirements: List[DataRequirement]
    api_requirements: List[ApiRequirement]
    security_requirements: List[Requirement]
    performance_requirements: List[Requirement]
    integration_requirements: List[IntegrationRequirement]
    constraints: List[Requirement]
    assumptions: List[Assumption]
    risks: List[Risk]
    acceptance_criteria: List[AcceptanceCriteriaEntry]
    open_questions: List[OpenQuestion]


# ── Module E: feasibility ──────────────────────────────────────────────────

Assessment = Literal["feasible", "feasible_with_risks", "challenging", "not_feasible", "insufficient_information"]
FEASIBILITY_DIMENSIONS = (
    "technical", "operational", "cost", "time_complexity", "infrastructure", "integration", "security",
)


class FeasibilityDimension(ContractModel):
    dimension: Literal["technical", "operational", "cost", "time_complexity", "infrastructure", "integration", "security"]
    assessment: Assessment
    rationale: Text
    basis: Literal["evidence", "estimate"]
    related_requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=30)


class EffortEstimate(ContractModel):
    """Always an estimate, expressed as a qualitative or ranged value, never a single exact figure."""

    range: ShortText
    confidence: Level
    assumptions: List[ShortText] = Field(min_length=1, max_length=15)


class FeasibilityRisk(ContractModel):
    description: Text
    likelihood: Level
    impact: Level
    mitigation: Text
    related_requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class FeasibilityReport(ContractModel):
    overall_assessment: Assessment
    summary: Text
    complexity: Literal["low", "medium", "high", "very_high"]
    dimensions: List[FeasibilityDimension] = Field(min_length=len(FEASIBILITY_DIMENSIONS), max_length=len(FEASIBILITY_DIMENSIONS))
    effort_estimate: Optional[EffortEstimate] = None
    cost_considerations: List[ShortText] = Field(default_factory=list, max_length=20)
    infrastructure_requirements: List[ShortText] = Field(default_factory=list, max_length=20)
    key_risks: List[FeasibilityRisk] = Field(default_factory=list, max_length=20)
    dependencies: List[ShortText] = Field(default_factory=list, max_length=20)
    implementation_challenges: List[ShortText] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _all_dimensions_once(self) -> "FeasibilityReport":
        got = [d.dimension for d in self.dimensions]
        missing = sorted(set(FEASIBILITY_DIMENSIONS) - set(got))
        if missing or len(got) != len(set(got)):
            raise ValueError(f"each feasibility dimension must appear exactly once (missing: {', '.join(missing) or 'none'})")
        return self

    def referenced_requirement_ids(self) -> set:
        refs = {r for d in self.dimensions for r in d.related_requirement_ids}
        refs.update(r for k in self.key_risks for r in k.related_requirement_ids)
        return refs


# ── Module F: technology recommendations ───────────────────────────────────

TECH_CATEGORIES = (
    "frontend", "backend", "database", "authentication", "storage", "ai_llm",
    "background_jobs", "hosting", "monitoring", "testing",
)


class Alternative(ContractModel):
    technology: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    reason_not_selected: Text


class TechnologyRecommendation(ContractModel):
    category: Literal[
        "frontend", "backend", "database", "authentication", "storage", "ai_llm",
        "background_jobs", "hosting", "monitoring", "testing",
    ]
    applicability: Literal["required", "recommended", "optional", "not_needed"]
    technology: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    rationale: Text
    advantages: List[ShortText] = Field(default_factory=list, max_length=10)
    trade_offs: List[ShortText] = Field(default_factory=list, max_length=10)
    alternatives: List[Alternative] = Field(default_factory=list, max_length=5)
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _justified(self) -> "TechnologyRecommendation":
        if self.applicability != "not_needed" and not self.trade_offs:
            raise ValueError(f"{self.category} recommendation must state at least one trade-off")
        return self


class TechnologyStack(ContractModel):
    summary: Text
    recommendations: List[TechnologyRecommendation] = Field(min_length=len(TECH_CATEGORIES), max_length=len(TECH_CATEGORIES))
    considered_constraints: List[ShortText] = Field(default_factory=list, max_length=20)
    preference_notes: List[ShortText] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _all_categories_once(self) -> "TechnologyStack":
        got = [r.category for r in self.recommendations]
        missing = sorted(set(TECH_CATEGORIES) - set(got))
        if missing or len(got) != len(set(got)):
            raise ValueError(f"each technology category must appear exactly once (missing: {', '.join(missing) or 'none'})")
        return self

    def referenced_requirement_ids(self) -> set:
        return {r for rec in self.recommendations for r in rec.requirement_ids}


# ── Module G: architecture ─────────────────────────────────────────────────

class Component(ContractModel):
    id: ComponentId
    name: Name
    kind: Literal[
        "frontend", "backend_service", "worker", "database", "cache", "queue", "storage",
        "external_service", "gateway", "other",
    ]
    responsibility: Text
    technologies: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=10
    )
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=40)
    depends_on: List[ComponentId] = Field(default_factory=list, max_length=20)


class DataFlow(ContractModel):
    id: FlowId
    source: ComponentId
    target: ComponentId
    description: Text
    data: ShortText
    protocol: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]] = None


class ExternalIntegration(ContractModel):
    name: Name
    purpose: Text
    component_id: ComponentId
    requirement_ids: List[RequirementId] = Field(default_factory=list, max_length=20)


class EntityDesign(ContractModel):
    entity: Name
    description: Text
    key_fields: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = Field(
        default_factory=list, max_length=30
    )
    relationships: List[ShortText] = Field(default_factory=list, max_length=20)


class ApiBoundary(ContractModel):
    name: Name
    owner_component_id: ComponentId
    style: Literal["rest", "graphql", "grpc", "events", "other"]
    description: Text
    consumers: List[ShortText] = Field(default_factory=list, max_length=10)


class SecurityBoundary(ContractModel):
    name: Name
    description: Text
    component_ids: List[ComponentId] = Field(default_factory=list, max_length=20)


class Deployment(ContractModel):
    summary: Text
    environments: List[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]] = Field(
        default_factory=list, max_length=10
    )
    topology: Text


class ArchitectureDecision(ContractModel):
    id: DecisionId
    title: Name
    decision: Text
    rationale: Text
    alternatives: List[ShortText] = Field(default_factory=list, max_length=10)
    consequences: List[ShortText] = Field(default_factory=list, max_length=10)


class ArchitectureSpec(ContractModel):
    overview: Text
    style: Literal["monolith", "modular_monolith", "microservices", "serverless", "event_driven", "hybrid"]
    components: List[Component] = Field(min_length=1, max_length=40)
    data_flows: List[DataFlow] = Field(default_factory=list, max_length=80)
    external_integrations: List[ExternalIntegration] = Field(default_factory=list, max_length=30)
    data_model: List[EntityDesign] = Field(default_factory=list, max_length=60)
    api_boundaries: List[ApiBoundary] = Field(default_factory=list, max_length=30)
    authn_authz: List[Text] = Field(default_factory=list, max_length=20)
    security_boundaries: List[SecurityBoundary] = Field(default_factory=list, max_length=20)
    deployment: Deployment
    decisions: List[ArchitectureDecision] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _references(self) -> "ArchitectureSpec":
        ids = [c.id for c in self.components]
        _require_unique(ids, "component")
        _require_unique([f.id for f in self.data_flows], "data flow")
        _require_unique([d.id for d in self.decisions], "decision")
        known = set(ids)
        for c in self.components:
            _require_known(c.depends_on, known, "component", c.id)
            if c.id in c.depends_on:
                raise ValueError(f"component {c.id} cannot depend on itself")
        for f in self.data_flows:
            _require_known([f.source, f.target], known, "component", f.id)
        for e in self.external_integrations:
            _require_known([e.component_id], known, "component", e.name)
        for a in self.api_boundaries:
            _require_known([a.owner_component_id], known, "component", a.name)
        for b in self.security_boundaries:
            _require_known(b.component_ids, known, "component", b.name)
        return self

    def referenced_requirement_ids(self) -> set:
        refs = {r for c in self.components for r in c.requirement_ids}
        refs.update(r for e in self.external_integrations for r in e.requirement_ids)
        return refs


class ArchitectureDocument(ContractModel):
    """Stored architecture artifact: the spec plus diagrams derived from it deterministically."""

    spec: ArchitectureSpec
    component_diagram_mermaid: str


# ── Module H: Intelligence → Boom contract ─────────────────────────────────

ArtifactKind = Literal["requirements", "clarification_round", "srs", "feasibility", "technology", "architecture", "specification"]


class ArtifactRef(ContractModel):
    kind: ArtifactKind
    artifact_id: str
    version: int = Field(ge=1)
    schema_version: str
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    based_on: Dict[str, int] = Field(default_factory=dict)


class ProjectRef(ContractModel):
    project_id: str
    organization_id: str
    name: str


class SourceIdea(ContractModel):
    revision: int = Field(ge=1)
    idea: IdeaInput


class ValidationIssue(ContractModel):
    code: str
    message: str
    path: Optional[str] = None


class SpecificationValidation(ContractModel):
    status: Literal["valid", "valid_with_warnings", "invalid"]
    ready_for_planning: bool
    errors: List[ValidationIssue] = Field(default_factory=list)
    warnings: List[ValidationIssue] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> "SpecificationValidation":
        if self.errors and (self.status != "invalid" or self.ready_for_planning):
            raise ValueError("a specification with errors must be 'invalid' and not ready for planning")
        if not self.errors and self.status == "invalid":
            raise ValueError("status 'invalid' requires at least one error")
        return self


class ProjectSpecification(ContractModel):
    """
    The machine-readable project specification handed to Boom Engine.

    Boom will only plan from a specification whose validation says
    `ready_for_planning`; it must check `contract` and the MAJOR part of
    `schema_version` before reading anything else.
    """

    contract: Literal["buildsphere.project-specification"] = SPECIFICATION_CONTRACT
    schema_version: str = SCHEMA_VERSION
    specification_version: Optional[int] = Field(default=None, ge=1)
    generated_at: datetime
    project: ProjectRef
    source: SourceIdea
    requirements: Optional[RequirementSet] = None
    clarifications: List[ClarificationRecord] = Field(default_factory=list)
    feasibility: Optional[FeasibilityReport] = None
    technology: Optional[TechnologyStack] = None
    architecture: Optional[ArchitectureSpec] = None
    artifacts: List[ArtifactRef] = Field(default_factory=list)
    assumptions: List[Assumption] = Field(default_factory=list)
    unresolved_questions: List[ClarificationRecord] = Field(default_factory=list)
    validation: SpecificationValidation
