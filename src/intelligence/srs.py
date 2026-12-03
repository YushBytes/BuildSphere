"""SRS assembly and rendering. Requirement sections come from the validated requirement set, not from the LLM."""

from .contracts.v1 import (
    AcceptanceCriteriaEntry,
    ClarificationRecord,
    IdeaInput,
    OpenQuestion,
    RequirementSet,
    SrsDocument,
    SrsNarrative,
)

SECURITY_CATEGORIES = {"security", "privacy", "compliance"}
PERFORMANCE_CATEGORIES = {"performance", "scalability", "availability", "reliability"}


def check_narrative(narrative: SrsNarrative, rs: RequirementSet) -> list[str]:
    issues = []
    unknown_reqs = sorted(narrative.referenced_requirement_ids() - rs.requirement_ids())
    if unknown_reqs:
        issues.append(f"references unknown requirement ids: {', '.join(unknown_reqs)}")
    unknown_roles = sorted(narrative.referenced_role_ids() - {r.id for r in rs.user_roles})
    if unknown_roles:
        issues.append(f"references unknown role ids: {', '.join(unknown_roles)}")
    return issues


def assemble(
    idea: IdeaInput, rs: RequirementSet, narrative: SrsNarrative, clarifications: list[ClarificationRecord]
) -> SrsDocument:
    reqs = rs.requirements
    nfrs = [r for r in reqs if r.type == "non_functional"]
    return SrsDocument(
        title=idea.title,
        project_overview=narrative.project_overview,
        problem_statement=narrative.problem_statement,
        objectives=narrative.objectives,
        scope=narrative.scope,
        stakeholders=narrative.stakeholders,
        user_roles=rs.user_roles,
        functional_requirements=[r for r in reqs if r.type == "functional"],
        non_functional_requirements=nfrs,
        user_stories=rs.user_stories,
        use_cases=narrative.use_cases,
        business_rules=[r for r in reqs if r.type == "business_rule"],
        data_requirements=narrative.data_requirements,
        api_requirements=narrative.api_requirements,
        security_requirements=[r for r in nfrs if r.category in SECURITY_CATEGORIES],
        performance_requirements=[r for r in nfrs if r.category in PERFORMANCE_CATEGORIES],
        integration_requirements=narrative.integration_requirements,
        constraints=[r for r in reqs if r.type == "constraint"],
        assumptions=rs.assumptions,
        risks=rs.risks,
        acceptance_criteria=[
            AcceptanceCriteriaEntry(requirement_id=r.id, criteria=list(r.acceptance_criteria))
            for r in reqs
            if r.acceptance_criteria
        ],
        open_questions=[
            OpenQuestion(id=c.id, question=c.question, priority=c.priority, blocks_architecture=c.blocks_architecture)
            for c in clarifications
            if c.status == "open"
        ],
    )


def _md_escape(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def render_markdown(doc: SrsDocument, *, version: int) -> str:
    out: list[str] = [f"# Software Requirements Specification: {_md_escape(doc.title)}", "", f"_Version {version}_", ""]

    def section(n: int, title: str) -> None:
        out.extend(["", f"## {n}. {title}", ""])

    def reqs_table(items) -> None:
        if not items:
            out.append("_None._")
            return
        out.append("| ID | Title | Priority | Origin | Description |")
        out.append("|---|---|---|---|---|")
        for r in items:
            out.append(f"| {r.id} | {_md_escape(r.title)} | {r.priority} | {r.origin} | {_md_escape(r.description)} |")

    def bullets(items) -> None:
        out.extend([f"- {_md_escape(i)}" for i in items] or ["_None._"])

    section(1, "Project overview")
    out.append(_md_escape(doc.project_overview))
    section(2, "Problem statement")
    out.append(_md_escape(doc.problem_statement))
    section(3, "Objectives")
    bullets(doc.objectives)
    section(4, "Scope")
    out.append("**In scope**")
    bullets(doc.scope.in_scope)
    out.append("")
    out.append("**Out of scope**")
    bullets(doc.scope.out_of_scope)
    section(5, "Stakeholders")
    bullets([f"{s.name}: {s.interest}" for s in doc.stakeholders])
    section(6, "User roles")
    bullets([f"{r.id} {r.name} ({r.origin}): {r.description}" for r in doc.user_roles])
    section(7, "Functional requirements")
    reqs_table(doc.functional_requirements)
    section(8, "Non-functional requirements")
    reqs_table(doc.non_functional_requirements)
    section(9, "User stories")
    bullets(
        [
            f"{s.id} As {s.role_id}, I want {s.goal} so that {s.benefit} [{', '.join(s.requirement_ids)}]"
            for s in doc.user_stories
        ]
    )
    section(10, "Use cases")
    for u in doc.use_cases:
        out.append(
            f"**{u.id} {_md_escape(u.name)}** (actor {u.actor_role_id}; realizes {', '.join(u.requirement_ids)})"
        )
        out.extend([f"{i}. {_md_escape(step)}" for i, step in enumerate(u.main_flow, 1)])
        out.append("")
    if not doc.use_cases:
        out.append("_None._")
    section(11, "Business rules")
    reqs_table(doc.business_rules)
    section(12, "Data requirements")
    bullets(
        [
            f"{d.entity} ({d.sensitivity}{', retention: ' + d.retention if d.retention else ''}): {d.description}"
            for d in doc.data_requirements
        ]
    )
    section(13, "API requirements")
    bullets([f"{a.name}: {a.description}" for a in doc.api_requirements])
    section(14, "Security requirements")
    reqs_table(doc.security_requirements)
    section(15, "Performance requirements")
    reqs_table(doc.performance_requirements)
    section(16, "Integration requirements")
    bullets([f"{i.system}: {i.purpose}" for i in doc.integration_requirements])
    section(17, "Constraints")
    reqs_table(doc.constraints)
    section(18, "Assumptions")
    bullets([f"{a.id} {a.statement}" for a in doc.assumptions])
    section(19, "Risks")
    bullets(
        [
            f"{k.id} ({k.likelihood} likelihood, {k.impact} impact) {k.description}; mitigation: {k.mitigation}"
            for k in doc.risks
        ]
    )
    section(20, "Acceptance criteria")
    for entry in doc.acceptance_criteria:
        out.append(f"**{entry.requirement_id}**")
        out.extend([f"- {_md_escape(c)}" for c in entry.criteria])
    if not doc.acceptance_criteria:
        out.append("_None._")
    section(21, "Open questions")
    bullets(
        [
            f"{q.id} ({q.priority}{', blocks architecture' if q.blocks_architecture else ''}) {q.question}"
            for q in doc.open_questions
        ]
    )
    return "\n".join(out) + "\n"
