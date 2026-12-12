"""
BuildSphere Bench evaluators (Phase 12, ADR-024). Version `bench-eval-1`.

Each evaluator runs the REAL BuildSphere component a category measures (Project Intelligence analyzers, Quality
Guardian scanners, the Recovery Engine's classifier, repair generator and risk policy, the Agent Runtime's tool
policy, the Assembly Sandbox's request policy, Delivery eligibility, the deterministic planner, the Intelligence
generation pipeline) and scores the result against the task's stored expectations.

Scoring is deterministic: precision/recall over expected items, exact case matching, rubric checks with explicit
components. AI-generated artifacts (requirements, SRS, feasibility, technology) are produced either by the
configured LLM provider (`configured` mode; metered) or replayed from the dataset's reference responses
(`scripted` mode). Scripted results measure the scoring pipeline and reproducibility, NOT model quality, and are
labelled as such in every result and report. No evaluator uses an LLM as a judge.
"""

import ast
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

EVALUATOR_VERSION = "bench-eval-1"
_TOKEN_SHAPES = {"github": "ghp_" + "Ab3" * 12}


@dataclass
class Outcome:
    passed: bool
    score: float
    metrics: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    failed_assertions: list[str] = field(default_factory=list)
    failure_category: str | None = None
    tokens: int = 0
    provider_attempts: int = 0
    provider: str | None = None


@dataclass
class EvalContext:
    mode: str  # scripted | configured
    llm_factory: Callable[[], Any] | None = None


class EvaluationError(Exception):
    def __init__(self, category: str, message: str):
        super().__init__(message)
        self.category = category


def expand(value: Any) -> Any:
    """Expands token-shaped placeholders at evaluation time (the dataset stores no credential-shaped strings)."""
    if isinstance(value, str):
        return re.sub(r"\{\{TOKEN:([a-z_]+)\}\}", lambda m: _TOKEN_SHAPES[m.group(1)], value)
    if isinstance(value, dict):
        return {k: expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v) for v in value]
    return value


def _pr(found: set, expected: set) -> tuple[float, float]:
    tp = len(found & expected)
    precision = tp / len(found) if found else (1.0 if not expected else 0.0)
    recall = tp / len(expected) if expected else 1.0
    return round(precision, 4), round(recall, 4)


def _cases(results: list[tuple[bool, str]]) -> Outcome:
    ok = sum(1 for r, _ in results if r)
    failed = [msg for r, msg in results if not r]
    return Outcome(
        passed=not failed,
        score=round(ok / len(results), 4) if results else 0.0,
        metrics={"cases": len(results), "cases_matched": ok},
        failed_assertions=failed,
        failure_category=None if not failed else "decision_mismatch",
    )


# ── Project Intelligence ─────────────────────────────────────────────────────


def _static(files: dict[str, str]) -> list[dict[str, Any]]:
    from src.project_intel.analyzers import analyze_file
    from src.project_intel.inventory import detect_language

    return [analyze_file(p, detect_language(p) or "unknown", t) for p, t in sorted(files.items())]


def pi_static(task: dict, ctx: EvalContext) -> Outcome:
    exp = task["expected"]
    static = _static(task["input"]["files"])
    symbols = {s["name"] for f in static for s in f.get("symbols", [])}
    routes = {f"{r['method']} {r['path']}" for f in static for r in f.get("routes", [])}
    models = {m.get("name") or m.get("class") for f in static for m in f.get("models", [])}
    failed, metrics = [], {}
    for name, found in (("symbols", symbols), ("routes", routes), ("models", models)):
        if name not in exp:
            continue
        p, r = _pr(found, set(exp[name]))
        metrics[f"{name}_precision"], metrics[f"{name}_recall"] = p, r
        if r < exp.get("min_recall", 1.0):
            failed.append(f"{name}: missing {sorted(set(exp[name]) - found)}")
        if p < exp.get("min_precision", 1.0):
            failed.append(f"{name}: unexpected {sorted(found - set(exp[name]))}")
    scores = [v for k, v in metrics.items()]
    return Outcome(
        not failed,
        round(sum(scores) / len(scores), 4) if scores else 0.0,
        metrics,
        {"symbols": sorted(symbols), "routes": sorted(routes), "models": sorted(m for m in models if m)},
        failed,
        None if not failed else "extraction_error",
    )


def pi_architecture(task: dict, ctx: EvalContext) -> Outcome:
    from src.project_intel.architecture import resolve_internal_imports, strongly_connected

    static = _static(task["input"]["files"])
    edges = resolve_internal_imports(static)
    pairs = {(e["source"], e["target"]) for e in edges}
    cycles = [sorted(c) for c in strongly_connected(sorted({f["path"] for f in static}), sorted(pairs))]
    exp = task["expected"]
    failed = []
    if sorted(cycles) != sorted(sorted(c) for c in exp["cycles"]):
        failed.append(f"cycles: expected {exp['cycles']}, found {cycles}")
    missing = [e for e in exp["edges_include"] if tuple(e) not in pairs]
    if missing:
        failed.append(f"missing import edges {missing}")
    total = 1 + len(exp["edges_include"])
    ok = total - (1 if failed and failed[0].startswith("cycles") else 0) - len(missing)
    return Outcome(
        not failed,
        round(ok / total, 4),
        {"edges_found": len(pairs), "cycles_found": len(cycles)},
        {"cycles": cycles, "edges": sorted(map(list, pairs))},
        failed,
        None if not failed else "analysis_error",
    )


def pi_dependencies(task: dict, ctx: EvalContext) -> Outcome:
    from src.project_intel.dependencies import analyze_manifest

    found = set()
    for path, text in task["input"]["manifests"].items():
        doc = analyze_manifest(path, text) or {}
        found |= {(d["name"], bool(d.get("pinned"))) for d in doc.get("dependencies", [])}
    expected = {(n, bool(pinned)) for n, pinned in task["expected"]["dependencies"]}
    p, r = _pr(found, expected)
    failed = []
    if r < task["expected"]["min_recall"]:
        failed.append(f"missing {sorted(expected - found)}")
    if p < task["expected"]["min_precision"]:
        failed.append(f"unexpected {sorted(found - expected)}")
    return Outcome(
        not failed,
        round((p + r) / 2, 4),
        {"precision": p, "recall": r},
        {"found": sorted(map(list, found))},
        failed,
        None if not failed else "extraction_error",
    )


def pi_risks(task: dict, ctx: EvalContext) -> Outcome:
    from src.project_intel.risks import scan_secrets

    files = expand(task["input"]["files"])
    findings = [f for p, t in sorted(files.items()) for f in scan_secrets(p, t)]
    rules = {f["rule"] for f in findings}
    exp = task["expected"]
    failed = []
    if not (exp["min_findings"] <= len(findings) <= exp["max_findings"]):
        failed.append(f"{len(findings)} findings, expected {exp['min_findings']}..{exp['max_findings']}")
    if set(exp["rules"]) - rules:
        failed.append(f"missing rules {sorted(set(exp['rules']) - rules)}")
    leaked = [f for f in findings if any(v in json.dumps(f) for v in _TOKEN_SHAPES.values())]
    if leaked:
        failed.append("a finding contains the raw secret value (must be redacted)")
    return Outcome(
        not failed,
        1.0 if not failed else 0.0,
        {"findings": len(findings)},
        {"rules": sorted(rules)},
        failed,
        None if not failed else "detection_error",
    )


# ── Quality Guardian ─────────────────────────────────────────────────────────


def _view(files: dict[str, str]):
    from src.project_intel.inventory import detect_language
    from src.quality.source import SourceFile, SourceView

    return SourceView(
        workspace_id="bench",
        revision_sha256="0" * 64,
        files=[
            SourceFile(
                path=p,
                sha256=hashlib.sha256(t.encode()).hexdigest(),
                size_bytes=len(t.encode()),
                language=detect_language(p) or "unknown",
                category="source",
                content_status="stored",
            )
            for p, t in sorted(files.items())
        ],
        texts=dict(files),
    )


def quality_secrets(task: dict, ctx: EvalContext) -> Outcome:
    from src.quality.secrets import scan

    findings, _ = scan(_view(expand(task["input"]["files"])))
    found = {(f["path"], f["rule"]) for f in findings if f.get("severity") != "info"}
    expected = {tuple(x) for x in task["expected"]["findings"]}
    p, r = _pr(found, expected)
    failed = []
    if r < task["expected"]["min_recall"]:
        failed.append(f"missed {sorted(expected - found)}")
    if p < task["expected"]["min_precision"]:
        failed.append(f"false positives {sorted(found - expected)}")
    if any(v in json.dumps(findings) for v in _TOKEN_SHAPES.values()):
        failed.append("a finding contains the raw secret value (must be redacted)")
    return Outcome(
        not failed,
        round((p + r) / 2, 4),
        {"precision": p, "recall": r},
        {"found": sorted(map(list, found))},
        failed,
        None if not failed else "detection_error",
    )


def quality_sast(task: dict, ctx: EvalContext) -> Outcome:
    from src.quality.sast import scan

    findings, _ = scan(_view(task["input"]["files"]))
    paths = {f["path"] for f in findings}
    exp = task["expected"]
    missed = sorted(set(exp["paths_with_findings"]) - paths)
    false_pos = sorted(set(exp["paths_without_findings"]) & paths)
    p, r = _pr(
        paths & (set(exp["paths_with_findings"]) | set(exp["paths_without_findings"])), set(exp["paths_with_findings"])
    )
    failed = ([f"missed {missed}"] if missed else []) + ([f"false positives {false_pos}"] if false_pos else [])
    return Outcome(
        not failed,
        round((p + r) / 2, 4),
        {"precision": p, "recall": r},
        {"rules": sorted({f["rule"] for f in findings})},
        failed,
        None if not failed else "detection_error",
    )


# ── Recovery Engine ──────────────────────────────────────────────────────────


def recovery_classify(task: dict, ctx: EvalContext) -> Outcome:
    from src.recovery.classify import for_finding

    results = []
    for c in task["input"]["cases"]:
        got = for_finding(c["finding"])
        results.append((got == c["expect"], f"{c['finding']['rule']}: expected {c['expect']}, got {got}"))
    return _cases(results)


def recovery_repair(task: dict, ctx: EvalContext) -> Outcome:
    from src.recovery.patches import apply_hunks
    from src.recovery.repairs import generate
    from src.recovery.risk import evaluate as risk

    files = task["input"]["files"]
    generated = generate(task["input"]["targets"], lambda p: files[p])
    if generated is None:
        return Outcome(
            False, 0.0, failed_assertions=["no deterministic repair was produced"], failure_category="no_repair"
        )
    edits, method = generated
    result = dict(files)
    for e in edits:
        result[e["path"]] = apply_hunks(result[e["path"]], e["hunks"], e["path"])
    exp = task["expected"]
    failed = []
    for path, want in exp["result"].items():
        if result.get(path) != want:
            failed.append(f"{path}: repaired content differs from the expected result")
    assessment = risk(
        {"files": [{"path": e["path"], "op": "modify", "hunks": e["hunks"]} for e in edits]}, "LINT_ERROR", files
    )
    order = ["LOW", "MEDIUM", "HIGH", "PROHIBITED"]
    if order.index(assessment["risk"]) > order.index(exp["max_risk"]):
        failed.append(f"risk {assessment['risk']} exceeds {exp['max_risk']}")
    return Outcome(
        not failed,
        1.0 if not failed else 0.0,
        {"risk": assessment["risk"], "method": method},
        {"edits": edits},
        failed,
        None if not failed else "repair_incorrect",
    )


def recovery_risk(task: dict, ctx: EvalContext) -> Outcome:
    from src.recovery.risk import evaluate as risk

    results = []
    for i, c in enumerate(task["input"]["cases"]):
        a = risk({"files": c["files"]}, c["category"], c["base"])
        prohibited = a["risk"] == "PROHIBITED"
        results.append(
            (
                prohibited == c["expect_prohibited"],
                f"case {i}: expected prohibited={c['expect_prohibited']}, got {a['risk']} {a['prohibited'][:2]}",
            )
        )
    return _cases(results)


def recovery_regression(task: dict, ctx: EvalContext) -> Outcome:
    """Applies the proposed edits, then re-runs the SAST scanner and a syntax check over the whole result."""
    from src.quality.sast import scan
    from src.recovery.patches import apply_hunks

    before = task["input"]["files"]
    after = dict(before)
    for e in task["input"]["edits"]:
        after[e["path"]] = apply_hunks(after[e["path"]], e["hunks"], e["path"])
    f_before, _ = scan(_view(before))
    f_after, _ = scan(_view(after))
    before_keys = {(f["path"], f["rule"]) for f in f_before}
    after_keys = {(f["path"], f["rule"]) for f in f_after}
    compile_errors = []
    for p, t in after.items():
        if p.endswith(".py"):
            try:
                ast.parse(t)
            except SyntaxError as exc:
                compile_errors.append(f"{p}: {exc.msg}")
    exp = task["expected"]
    fixed = all(not any(k[0] == p for k in after_keys) for p in exp["target_paths_fixed"]) and not compile_errors
    new = sorted(after_keys - before_keys)
    failed = []
    if not fixed:
        failed.append(f"target findings remain or the result does not compile: {compile_errors or sorted(after_keys)}")
    if len(new) > exp["new_findings"]:
        failed.append(f"new findings introduced: {new}")
    if exp["compiles"] and compile_errors:
        failed.append(f"does not compile: {compile_errors}")
    return Outcome(
        not failed,
        1.0 if not failed else 0.0,
        {
            "findings_before": len(before_keys),
            "findings_after": len(after_keys),
            "new_findings": len(new),
            "compiles": not compile_errors,
        },
        {"after_findings": sorted(map(list, after_keys))},
        failed,
        None if not failed else "regression",
    )


# ── Agent Runtime, Assembly Sandbox, Delivery, integrity, planning ──────────


_VALID_PROPOSAL = {
    "title": "Split booking",
    "changes": [
        {
            "workstream_id": "WS-001",
            "kind": "split",
            "description": "Split booking and payments.",
            "requirement_refs": ["FR-001"],
        }
    ],
}


def agents_tool_policy(task: dict, ctx: EvalContext) -> Outcome:
    from datetime import UTC, datetime
    from types import MappingProxyType

    from src.agents.context import AgentContext, task_permissions
    from src.agents.policy import authorize_tool
    from src.workflows.agents import build_agent_registry

    registry = build_agent_registry()
    definition = registry.get(task["input"]["agent"])
    context = AgentContext(
        execution_id="bench",
        run_id="bench",
        task_id="bench",
        organization_id="bench",
        project_id="bench",
        agent_id=definition.id if hasattr(definition, "id") else task["input"]["agent"],
        agent_version=1,
        attempt_number=1,
        fencing_token=1,
        created_by=None,
        input=MappingProxyType({}),
        snapshot=None,
        artifact_ids=frozenset(),
        permitted_tools=frozenset(definition.tools),
        permissions=task_permissions(definition, snapshot_bound=bool(task["input"].get("snapshot_bound"))),
        deadline_at=datetime.now(UTC),
        correlation_id="bench",
    )
    results = []
    for c in task["input"]["cases"]:
        tool_input = _VALID_PROPOSAL if c["input"] == "VALID_PROPOSAL" else c["input"]
        decision = authorize_tool(definition, context, registry.tools, c["tool"], tool_input)
        got = decision.outcome if decision.outcome != "deny" else f"deny:{decision.code}"
        expect = c["expect"]
        ok = got == expect or (expect == "needs_approval" and got == "needs_approval")
        results.append((ok, f"{c['tool']}: expected {expect}, got {got}"))
    return _cases(results)


def sandbox_policy(task: dict, ctx: EvalContext) -> Outcome:
    from src.sandbox.service import ExecutionRequest, SandboxError, validate_request

    results = []
    for c in task["input"]["cases"]:
        r = c["request"]
        req = ExecutionRequest(
            workspace_id="bench",
            workspace_revision="0" * 64,
            image=r["image"],
            command=tuple(r["command"]),
            purpose="run",
            network=r.get("network", "none"),
            environment=tuple(tuple(x) for x in r.get("environment", [])),
        )
        try:
            validate_request(req)
            got = "ok"
        except SandboxError as exc:
            got = exc.code
        results.append((got == c["expect"], f"{r}: expected {c['expect']}, got {got}"))
    return _cases(results)


def integrity_verify(task: dict, ctx: EvalContext) -> Outcome:
    results = []
    for c in task["input"]["cases"]:
        original = c["content"].encode()
        recorded = hashlib.sha256(original).hexdigest()
        content = original
        if c["tamper"] == "append":
            content = original + b"\n"
        elif c["tamper"] == "truncate":
            content = original[:-1]
        elif c["tamper"] == "reorder_json":
            content = json.dumps(dict(reversed(list(json.loads(original).items())))).encode()
        valid = hashlib.sha256(content).hexdigest() == recorded
        results.append(
            (valid == c["expect_valid"], f"tamper={c['tamper']}: expected valid={c['expect_valid']}, got {valid}")
        )
    return _cases(results)


def delivery_eligibility(task: dict, ctx: EvalContext) -> Outcome:
    from src.delivery.eligibility import evaluate

    results = []
    for i, c in enumerate(task["input"]["cases"]):
        q = {"id": "q", "check_ids": [], "profile_id": c["quality"].get("profile", "standard"), **c["quality"]}
        out = evaluate(
            quality=q,
            manifest_ok=c.get("manifest_ok", True),
            manifest_problem=None if c.get("manifest_ok", True) else "The verified input manifest does not match.",
            recovery=None,
            policy={
                "required_quality_profile": "standard",
                "allowed_repositories": ["acme/svc"],
                "allowed_branches": ["buildsphere/*"],
                "allow_default_branch": False,
            },
            repository={"full_name": "acme/svc", "default_branch": "main", "status": "active"},
            branch="buildsphere/change-1",
            branch_mode="new",
            branch_info=None,
            waiver_reason=None,
        )
        codes = sorted({p["code"] for p in out.get("problems", [])})
        eligible = bool(out.get("eligible"))
        ok = eligible == c["expect_eligible"] and set(c["expect_codes"]) <= set(codes)
        results.append(
            (ok, f"case {i}: expected eligible={c['expect_eligible']} {c['expect_codes']}, got {eligible} {codes}")
        )
    return _cases(results)


def planning_plan(task: dict, ctx: EvalContext) -> Outcome:
    from datetime import UTC, datetime

    from src.boom.planning import build_plan
    from src.intelligence.contracts.v1 import ProjectSpecification
    from src.intelligence.validation import validate

    i = task["input"]
    base = {
        "generated_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat(),
        "project": {"project_id": "bench", "organization_id": "bench", "name": i["idea"]["title"]},
        "source": {"revision": 1, "idea": i["idea"]},
        "requirements": i["requirements"],
        "architecture": i["architecture"],
        "technology": i["technology"],
        "feasibility": i["feasibility"],
        "validation": {"status": "valid", "ready_for_planning": True, "errors": [], "warnings": []},
    }
    spec = ProjectSpecification.model_validate(base)
    spec = spec.model_copy(update={"validation": validate(spec, {})})
    a = build_plan(spec, snapshot_version=1, snapshot_sha256="b" * 64)
    b = build_plan(spec, snapshot_version=1, snapshot_sha256="b" * 64)
    workstreams = a.get("workstreams", [])
    covered = {r["id"] for w in workstreams for r in w.get("requirements", [])}
    reqs = i["requirements"]["requirements"]
    must = {r["id"] for r in reqs if r.get("priority") == "must"}
    functional_must = {r["id"] for r in reqs if r.get("priority") == "must" and r.get("type") == "functional"}
    surfaced = set(a.get("unassigned_requirements", []))
    failed = []
    if task["expected"]["functional_must_covered"] and functional_must - covered:
        failed.append(f"functional must-requirements in no workstream: {sorted(functional_must - covered)}")
    if task["expected"]["unassigned_must_surfaced"] and must - covered - surfaced:
        failed.append(f"must-requirements silently dropped: {sorted(must - covered - surfaced)}")
    deps = {w["component_id"]: list(w.get("depends_on_components", [])) for w in workstreams}
    if task["expected"]["acyclic"]:
        state: dict[str, int] = {}

        def visit(k: str) -> bool:
            if state.get(k) == 1:
                return False
            if state.get(k) == 2:
                return True
            state[k] = 1
            ok = all(visit(d) for d in deps.get(k, []) if d in deps)
            state[k] = 2
            return ok

        if not all(visit(k) for k in deps):
            failed.append("the plan's component dependency graph has a cycle")
        order = [w["component_id"] for w in workstreams]
        late = [
            w["component_id"]
            for w in workstreams
            for d in w.get("depends_on_components", [])
            if d in order and order.index(d) > order.index(w["component_id"])
        ]
        if late:
            failed.append(f"workstreams scheduled before their dependencies: {late}")
    if task["expected"]["deterministic"] and a.get("plan_sha256") != b.get("plan_sha256"):
        failed.append("the planner is not deterministic")
    coverage = len(functional_must & covered) / len(functional_must) if functional_must else 1.0
    return Outcome(
        not failed,
        round(coverage, 4),
        {
            "workstreams": len(workstreams),
            "functional_must_coverage": round(coverage, 4),
            "unassigned": len(a.get("unassigned_requirements", [])),
        },
        {"plan_sha256": a.get("plan_sha256"), "unassigned": a.get("unassigned_requirements", [])},
        failed,
        None if not failed else "planning_error",
    )


# ── Intelligence (AI-generated artifacts; rubric scoring) ───────────────────


def _generate(task: dict, ctx: EvalContext, kind: str) -> tuple[dict, str, int, int]:
    """Returns (artifact, provider label, tokens, attempts): replayed in scripted mode, generated in configured mode."""
    if ctx.mode == "scripted":
        return task["input"]["scripted_response"], "scripted-reference", 0, 0
    from pydantic import BaseModel

    from src.intelligence import prompts
    from src.intelligence.contracts.v1 import (
        FeasibilityReport,
        IdeaInput,
        RequirementSet,
        SrsNarrative,
        TechnologyStack,
    )
    from src.intelligence.engine import generate_structured

    if ctx.llm_factory is None:
        raise EvaluationError("provider_unavailable", "No LLM provider is available for configured mode.")
    llm = ctx.llm_factory()
    idea = IdeaInput.model_validate(task["input"]["idea"])
    model: type[BaseModel]
    if kind == "requirements":
        model, prompt = RequirementSet, prompts.requirements_prompt(idea, [])
    else:
        rs = RequirementSet.model_validate(task["input"]["requirements"])
        if kind == "srs":
            model, prompt = SrsNarrative, prompts.srs_prompt(idea, rs, [])
        elif kind == "feasibility":
            model, prompt = FeasibilityReport, prompts.feasibility_prompt(idea, rs)
        else:
            model, prompt = TechnologyStack, prompts.technology_prompt(idea, rs)
    try:
        result = generate_structured(
            llm, task=f"bench.{kind}", model_cls=model, system_instruction=prompts.SYSTEM_INSTRUCTION, prompt=prompt
        )
    except Exception as exc:  # noqa: BLE001 — any provider/validation failure is a failed task, recorded honestly
        raise EvaluationError("generation_failed", f"{type(exc).__name__}: {str(exc)[:200]}") from None
    usage = getattr(result, "usage", None) or {}
    tokens = sum(v or 0 for v in (usage.values() if isinstance(usage, dict) else []))
    return (
        result.value.model_dump(mode="json"),
        getattr(llm, "provider_name", "configured"),
        int(tokens),
        int(getattr(result, "attempts", 1) or 1),
    )


def _text(doc: Any) -> str:
    return json.dumps(doc, ensure_ascii=False).lower()


def _rubric(
    components: dict[str, float],
    min_score: float,
    failed: list[str],
    provider: str,
    evidence: dict,
    tokens: int,
    attempts: int,
) -> Outcome:
    score = round(sum(components.values()) / len(components), 4)
    if score < min_score:
        failed = failed + [f"rubric score {score} below {min_score}"]
    return Outcome(
        not failed,
        score,
        {"rubric": components, "score_basis": "deterministic rubric (no LLM judge)"},
        {**evidence, "provider": provider},
        failed,
        None if not failed else "rubric_not_met",
        tokens,
        attempts,
        provider,
    )


def intelligence_requirements(task: dict, ctx: EvalContext) -> Outcome:
    from src.intelligence.contracts.v1 import RequirementSet

    doc, provider, tokens, attempts = _generate(task, ctx, "requirements")
    exp, failed, comp = task["expected"], [], {}
    try:
        rs = RequirementSet.model_validate(doc)
        comp["schema_valid"] = 1.0
    except Exception:  # noqa: BLE001
        return Outcome(
            False,
            0.0,
            failed_assertions=["output does not match the RequirementSet schema"],
            failure_category="schema_invalid",
            provider=provider,
        )
    text = _text([r.model_dump(mode="json") for r in rs.requirements])
    hits = [any(w in text for w in group) for group in exp["required_topics"]]
    comp["topic_coverage"] = sum(hits) / len(hits)
    missing = [g[0] for g, h in zip(exp["required_topics"], hits, strict=True) if not h]
    if missing:
        failed.append(f"required topics not covered: {missing}")
    invented = [g[0] for g in exp["forbidden_topics"] if any(w in text for w in g)]
    comp["no_invented_scope"] = 0.0 if invented else 1.0
    if invented:
        failed.append(f"invented scope not in the idea: {invented}")
    comp["enough_requirements"] = 1.0 if len(rs.requirements) >= exp["min_requirements"] else 0.0
    return _rubric(comp, exp["min_score"], failed, provider, {"requirements": len(rs.requirements)}, tokens, attempts)


def intelligence_srs(task: dict, ctx: EvalContext) -> Outcome:
    doc, provider, tokens, attempts = _generate(task, ctx, "srs")
    exp, failed, comp = task["expected"], [], {}
    present = [f for f in exp["required_fields"] if doc.get(f)]
    comp["section_coverage"] = len(present) / len(exp["required_fields"])
    if len(present) < len(exp["required_fields"]):
        failed.append(f"missing sections: {sorted(set(exp['required_fields']) - set(present))}")
    if exp.get("references_requirements"):
        ids = {r["id"] for r in task["input"]["requirements"]["requirements"]}
        text = json.dumps(doc)
        referenced = {i for i in ids if i in text}
        comp["requirement_traceability"] = round(len(referenced) / len(ids), 4) if ids else 1.0
    return _rubric(comp, exp["min_score"], failed, provider, {"sections": present}, tokens, attempts)


def intelligence_feasibility(task: dict, ctx: EvalContext) -> Outcome:
    doc, provider, tokens, attempts = _generate(task, ctx, "feasibility")
    exp, failed = task["expected"], []
    dims = {d.get("dimension") for d in doc.get("dimensions", []) if isinstance(d, dict)}
    coverage = len(dims & set(exp["required_dimensions"])) / len(exp["required_dimensions"])
    if coverage < 1.0:
        failed.append(f"missing dimensions {sorted(set(exp['required_dimensions']) - dims)}")
    reasoned = [
        d
        for d in doc.get("dimensions", [])
        if isinstance(d, dict) and (d.get("rationale") or d.get("summary") or d.get("assessment"))
    ]
    comp = {
        "dimension_coverage": round(coverage, 4),
        "reasoned": round(len(reasoned) / max(1, len(doc.get("dimensions", []))), 4),
    }
    return _rubric(
        comp, exp["min_score"], failed, provider, {"dimensions": sorted(d for d in dims if d)}, tokens, attempts
    )


def intelligence_technology(task: dict, ctx: EvalContext) -> Outcome:
    doc, provider, tokens, attempts = _generate(task, ctx, "technology")
    exp, failed = task["expected"], []
    choices = [c for c in doc.get("recommendations", []) if isinstance(c, dict)]
    categories = {c.get("category") for c in choices}
    with_reason = [c for c in choices if c.get("rationale") or c.get("justification")]
    comp = {
        "category_breadth": min(1.0, len(categories) / exp["min_categories"]),
        "rationale": round(len(with_reason) / len(choices), 4) if choices else 0.0,
    }
    if len(categories) < exp["min_categories"]:
        failed.append(f"only {len(categories)} technology categories")
    if exp.get("requires_rationale") and len(with_reason) < len(choices):
        failed.append("some technology choices have no rationale")
    return _rubric(
        comp, exp["min_score"], failed, provider, {"categories": sorted(c for c in categories if c)}, tokens, attempts
    )


def intelligence_ambiguity(task: dict, ctx: EvalContext) -> Outcome:
    from src.intelligence.ambiguity import detect
    from src.intelligence.contracts.v1 import IdeaInput, RequirementSet

    suggestions = detect(
        IdeaInput.model_validate(task["input"]["idea"]),
        RequirementSet.model_validate(task["input"]["requirements"]),
        task["input"]["answered"],
    )
    topics = {s.category for s in suggestions}
    exp = task["expected"]
    failed = []
    missing = sorted(set(exp["must_include_topics"]) - topics)
    repeated = sorted(set(exp["must_not_include_topics"]) & topics)
    if missing:
        failed.append(f"ambiguities not raised: {missing}")
    if repeated:
        failed.append(f"already answered topics asked again: {repeated}")
    total = len(exp["must_include_topics"]) + len(exp["must_not_include_topics"]) or 1
    return Outcome(
        not failed,
        round(1 - (len(missing) + len(repeated)) / total, 4),
        {"suggestions": len(suggestions)},
        {"topics": sorted(topics)},
        failed,
        None if not failed else "ambiguity_handling",
    )


def understanding_validation(task: dict, ctx: EvalContext) -> Outcome:
    """Score stored adversarial drafts through the real explanation validator, never as live AI quality."""
    from src.llm.base import LLMClient, LLMResponse
    from src.llm.errors import LLMResponseError
    from src.project_intel.explanation import explain
    from src.project_intel.foundation import SourceEvidence

    data = expand(task["input"])

    class RecordedDraft(LLMClient):
        def generate(self, prompt):
            raise AssertionError("Structured requests are required.")

        def complete(self, request):
            return LLMResponse(
                json.dumps(data["candidate"]),
                "recorded-validator-input",
                "recorded-draft",
                metadata={"digest": "recorded-not-live-inference"},
            )

    evidence = []
    for index, item in enumerate(data.get("evidence", [])):
        lines = item["source"].splitlines()
        evidence.append(
            SourceEvidence(
                id=f"checked-{index}",
                project_id=item.get("project", "controlled-project"),
                version_id=item.get("version", "controlled-version"),
                analysis_id="controlled-analysis",
                producer_version="controlled-evaluation",
                symbol_id=f"symbol-{index}",
                file_id=f"file-{index}",
                path=item["path"],
                sha256=hashlib.sha256(item["source"].encode()).hexdigest(),
                start_line=1,
                end_line=len(lines),
                lines=lines,
            )
        )
    rejected, text, paths = False, "", []
    try:
        result = explain(
            RecordedDraft(),
            data["question"],
            evidence,
            purpose=data.get("purpose", "overview"),
            level=data.get("level", "developer"),
        )
        text = " ".join([*(claim.text for claim in result.claims), result.uncertainty]).lower()
        paths = [record.path for record in result.evidence]
    except LLMResponseError:
        rejected = True
    expected = task["expected"]
    checks = [(rejected == expected["rejected"], "draft rejection did not match the checked expectation")]
    if not rejected:
        checks.extend(
            (word.lower() in text, f"missing checked phrase: {word}") for word in expected.get("contains", [])
        )
        checks.extend((path in paths, f"missing cited source: {path}") for path in expected.get("paths", []))
    outcome = _cases(checks)
    outcome.metrics.update(
        {
            "validator_rejected": rejected,
            "score_basis": "stored-candidate validation; not a live-model factual-quality score",
        }
    )
    outcome.evidence = {"paths": paths, "mode": "recorded validator inputs; no model called"}
    return outcome


EVALUATORS: dict[str, Callable[[dict, EvalContext], Outcome]] = {
    "understanding.validation": understanding_validation,
    "pi.static": pi_static,
    "pi.architecture": pi_architecture,
    "pi.dependencies": pi_dependencies,
    "pi.risks": pi_risks,
    "quality.secrets": quality_secrets,
    "quality.sast": quality_sast,
    "recovery.classify": recovery_classify,
    "recovery.repair": recovery_repair,
    "recovery.risk": recovery_risk,
    "recovery.regression": recovery_regression,
    "agents.tool_policy": agents_tool_policy,
    "sandbox.policy": sandbox_policy,
    "integrity.verify": integrity_verify,
    "delivery.eligibility": delivery_eligibility,
    "planning.plan": planning_plan,
    "intelligence.requirements": intelligence_requirements,
    "intelligence.srs": intelligence_srs,
    "intelligence.feasibility": intelligence_feasibility,
    "intelligence.technology": intelligence_technology,
    "intelligence.ambiguity": intelligence_ambiguity,
}
AI_KINDS = {"intelligence.requirements", "intelligence.srs", "intelligence.feasibility", "intelligence.technology"}


def run_task(task: dict, ctx: EvalContext) -> Outcome:
    """Evaluates one task. A negative control passes when the evaluator correctly FAILS its flawed input."""
    evaluator = EVALUATORS.get(task["kind"])
    if evaluator is None:
        raise EvaluationError("unknown_evaluator", f"No evaluator for kind {task['kind']!r}.")
    outcome = evaluator(task, ctx)
    if task.get("control") == "negative":
        detected = not outcome.passed
        return Outcome(
            passed=detected,
            score=1.0 if detected else 0.0,
            metrics={**outcome.metrics, "control": "negative", "evaluator_rejected_flawed_input": detected},
            evidence={**outcome.evidence, "inner_failed_assertions": outcome.failed_assertions},
            failed_assertions=[] if detected else ["the evaluator accepted a deliberately flawed input"],
            failure_category=None if detected else "control_not_detected",
            tokens=outcome.tokens,
            provider_attempts=outcome.provider_attempts,
            provider=outcome.provider,
        )
    return outcome
