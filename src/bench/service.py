"""
BuildSphere Bench service (Phase 12, ADR-024): datasets, runs, execution, reports and comparisons.

Integrity rules:
- A suite version is immutable. Loading a dataset file whose content differs from the stored hash for the same
  (suite, version) is refused (`DatasetTampered`); a change needs a new version.
- A run pins suite version, dataset hash, evaluator version, scoring hash and the hash of its exact task set at
  creation. Before each task runs, its stored content is re-hashed; a mismatch records `integrity_failed` and never
  produces a score.
- Results are insert-only (unique per run and task): duplicate completions are ignored, history is never rewritten.
- Comparisons are only made between runs with the same suite version, dataset, evaluator, scoring and task set;
  anything else is reported as incompatible, with the reasons, and no deltas are shown.
"""

import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .evaluators import AI_KINDS, EVALUATOR_VERSION, EvalContext, EvaluationError, run_task
from .models import BenchResult, BenchRun, BenchSuite, BenchTask

logger = logging.getLogger("buildsphere.bench")
DATASETS = Path(__file__).resolve().parent / "datasets"
MAX_TASKS_PER_RUN = 200
PROVIDER_MODES = ("scripted", "configured")
WORKFLOW = "bench_run"


class BenchError(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class DatasetTampered(BenchError):
    pass


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _task_content(t: dict) -> dict:
    return {
        k: t[k]
        for k in (
            "key",
            "category",
            "difficulty",
            "kind",
            "evaluation_method",
            "input",
            "expected",
            "constraints",
            "control",
            "scripted_only",
            "expected_artifacts",
        )
    }


def buildsphere_commit() -> str:
    """The commit this code was built from: BUILDSPHERE_COMMIT, else the repository's HEAD (read, never executed)."""
    import os

    if env := os.environ.get("BUILDSPHERE_COMMIT", "").strip():
        return env[:64]
    git = Path(__file__).resolve().parents[2] / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            ref = head[5:]
            ref_file = git / ref
            if ref_file.exists():
                return ref_file.read_text(encoding="utf-8").strip()[:64]
            for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
                if line.endswith(" " + ref):
                    return line.split(" ", 1)[0][:64]
        return head[:64]
    except OSError:
        return "unknown"


def load_dataset(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    for field in (
        "suite",
        "version",
        "dataset_version",
        "name",
        "description",
        "evaluator_version",
        "scoring",
        "tasks",
    ):
        if field not in doc:
            raise BenchError("INVALID_DATASET", f"Dataset {path.name} has no {field}.")
    keys = [t["key"] for t in doc["tasks"]]
    if len(keys) != len(set(keys)):
        raise BenchError("INVALID_DATASET", f"Dataset {path.name} has duplicate task keys.")
    from .evaluators import EVALUATORS

    unknown = sorted({t["kind"] for t in doc["tasks"]} - set(EVALUATORS))
    if unknown:
        raise BenchError("INVALID_DATASET", f"Dataset {path.name} uses unknown evaluators {unknown}.")
    weights = doc["scoring"].get("pillars", {})
    if abs(sum(weights.values()) - 1.0) > 1e-9 or any(w < 0 for w in weights.values()):
        raise BenchError("INVALID_SCORING", "Pillar weights must be non-negative and sum to 1.")
    missing = sorted({t["category"] for t in doc["tasks"]} - set(doc["scoring"].get("category_pillar", {})))
    if missing:
        raise BenchError("INVALID_SCORING", f"Categories without a pillar: {missing}.")
    return doc


def ensure_seeded(db: Session) -> list[BenchSuite]:
    """Loads every bundled dataset; existing versions are verified, never modified."""
    suites = []
    for path in sorted(DATASETS.glob("*.json")):
        doc = load_dataset(path)
        digest = sha256({k: v for k, v in doc.items() if k != "created"})
        existing = db.execute(
            select(BenchSuite).where(BenchSuite.key == doc["suite"], BenchSuite.version == doc["version"])
        ).scalar_one_or_none()
        if existing is not None:
            if existing.dataset_sha256 != digest:
                raise DatasetTampered(
                    "DATASET_TAMPERED",
                    f"{path.name} differs from the stored {doc['suite']} {doc['version']} "
                    "dataset; versions are immutable (publish a new version instead).",
                    409,
                )
            suites.append(existing)
            continue
        suite = BenchSuite(
            key=doc["suite"],
            version=doc["version"],
            name=doc["name"],
            description=doc["description"],
            category=doc.get("category", "core"),
            status="active",
            dataset_version=doc["dataset_version"],
            dataset_ref=f"src/bench/datasets/{path.name}",
            dataset_sha256=digest,
            evaluator_version=doc["evaluator_version"],
            scoring=doc["scoring"],
            scoring_sha256=sha256(doc["scoring"]),
            task_count=len(doc["tasks"]),
        )
        db.add(suite)
        db.flush()
        for t in doc["tasks"]:
            content = _task_content(t)
            db.add(
                BenchTask(
                    suite_id=suite.id,
                    key=t["key"],
                    category=t["category"],
                    difficulty=t["difficulty"],
                    kind=t["kind"],
                    evaluation_method=t["evaluation_method"],
                    control=t.get("control"),
                    scripted_only=bool(t.get("scripted_only")),
                    content=content,
                    content_sha256=sha256(content),
                    dataset_version=doc["dataset_version"],
                )
            )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another process seeded the same version concurrently
            suite = db.execute(
                select(BenchSuite).where(BenchSuite.key == doc["suite"], BenchSuite.version == doc["version"])
            ).scalar_one()
        suites.append(suite)
    return suites


def suite_or_404(db: Session, key: str, version: str) -> BenchSuite:
    ensure_seeded(db)
    s = db.execute(select(BenchSuite).where(BenchSuite.key == key, BenchSuite.version == version)).scalar_one_or_none()
    if s is None:
        raise BenchError("SUITE_NOT_FOUND", "No such benchmark suite version.", 404)
    return s


def tasks_of(db: Session, suite: BenchSuite) -> list[BenchTask]:
    return list(db.execute(select(BenchTask).where(BenchTask.suite_id == suite.id).order_by(BenchTask.key)).scalars())


def _task_set_sha(tasks: list[BenchTask]) -> str:
    return sha256(sorted((t.key, t.content_sha256) for t in tasks))


def create_run(
    db: Session,
    registry: Any,
    *,
    project: Any,
    user: Any,
    suite_key: str,
    suite_version: str,
    task_keys: list[str] | None,
    provider_mode: str,
    label: str | None,
    max_tokens: int | None,
    time_limit_seconds: int,
    idempotency_key: str | None,
) -> tuple[BenchRun, bool]:
    from src.boom.engine import service as engine
    from src.config import get_settings

    if provider_mode not in PROVIDER_MODES:
        raise BenchError("INVALID_PROVIDER_MODE", f"provider_mode must be one of {PROVIDER_MODES}.")
    if idempotency_key:
        prior = db.execute(
            select(BenchRun).where(BenchRun.project_id == project.id, BenchRun.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if prior is not None:
            return prior, False
    suite = suite_or_404(db, suite_key, suite_version)
    if suite.status != "active":
        raise BenchError("SUITE_RETIRED", "This suite version is retired.", 409)
    all_tasks = tasks_of(db, suite)
    selected = all_tasks if not task_keys else [t for t in all_tasks if t.key in set(task_keys)]
    if task_keys and len(selected) != len(set(task_keys)):
        unknown = sorted(set(task_keys) - {t.key for t in all_tasks})
        raise BenchError("UNKNOWN_TASKS", f"Unknown task keys: {unknown}.")
    if not selected or len(selected) > MAX_TASKS_PER_RUN:
        raise BenchError("INVALID_TASK_COUNT", f"A run needs 1..{MAX_TASKS_PER_RUN} tasks.")
    if not 30 <= time_limit_seconds <= 4 * 3600:
        raise BenchError("INVALID_TIME_LIMIT", "time_limit_seconds must be between 30 and 14400.")
    if max_tokens is not None and max_tokens <= 0:
        raise BenchError("INVALID_BUDGET", "max_tokens must be positive.")
    s = get_settings()
    uses_ai = any(t.kind in AI_KINDS and not t.scripted_only for t in selected)
    provider_config: dict[str, Any] = {
        "mode": provider_mode,
        "llm_provider": s.llm_provider if provider_mode == "configured" else "scripted-reference",
        "llm_model": s.gemini_model if provider_mode == "configured" and s.llm_provider == "gemini" else None,
        "uses_ai_tasks": uses_ai,
        "note": (
            "Scripted mode replays reference responses stored in the dataset: it measures the scoring pipeline "
            "and reproducibility, NOT model quality."
            if provider_mode == "scripted"
            else "Configured mode calls the configured LLM provider (metered against the organization's budgets)."
        ),
    }
    if provider_mode == "configured" and uses_ai and s.llm_provider == "fake":
        provider_config["note"] += (
            " The configured provider is the deterministic FAKE provider: AI tasks are expected to error."
        )
    run = BenchRun(
        organization_id=project.organization_id,
        project_id=project.id,
        suite_id=suite.id,
        suite_key=suite.key,
        suite_version=suite.version,
        dataset_sha256=suite.dataset_sha256,
        evaluator_version=EVALUATOR_VERSION,
        scoring_sha256=suite.scoring_sha256,
        task_set_sha256=_task_set_sha(selected),
        buildsphere_commit=buildsphere_commit(),
        provider_mode=provider_mode,
        provider_config=provider_config,
        execution_config={
            "task_keys": [t.key for t in selected],
            "max_tokens": max_tokens,
            "time_limit_seconds": time_limit_seconds,
            "max_tasks": MAX_TASKS_PER_RUN,
        },
        label=label,
        status="queued",
        idempotency_key=idempotency_key,
        totals={},
        created_by=user.id,
    )
    if suite.evaluator_version != EVALUATOR_VERSION:
        raise BenchError(
            "EVALUATOR_VERSION_MISMATCH",
            f"The suite needs evaluator {suite.evaluator_version}; this build has {EVALUATOR_VERSION}.",
            409,
        )
    db.add(run)
    db.flush()
    boom, _ = engine.create_run(
        db,
        registry,
        project_id=project.id,
        organization_id=project.organization_id,
        workflow_type=WORKFLOW,
        run_input={"bench_run_id": run.id},
        actor_id=user.id,
    )
    run.boom_run_id = boom.id
    from src.platform.services import audit

    audit.record(
        db,
        action="bench.run.created",
        resource_type="bench_run",
        resource_id=run.id,
        organization_id=project.organization_id,
        project_id=project.id,
        user_id=user.id,
        metadata={"suite": f"{suite.key}@{suite.version}", "tasks": len(selected), "provider_mode": provider_mode},
    )
    db.commit()
    return run, True


def _llm_factory(db: Session, run: BenchRun, ctx: Any):  # noqa: ANN202
    from src.llm.metering import MeteredLLMClient
    from src.llm.retry import RetryPolicy
    from src.platform.database import get_session_factory
    from src.platform.usage.service import LedgerMeter, UsageScope
    from src.workflows.intelligence import default_provider_factory

    def make():  # noqa: ANN202
        scope = UsageScope(
            organization_id=run.organization_id,
            project_id=run.project_id,
            user_id=run.created_by,
            run_id=ctx.run_id,
            task_id=ctx.task_id,
            attempt_number=ctx.attempt_number,
        )
        return MeteredLLMClient(
            default_provider_factory(),
            LedgerMeter(get_session_factory(), scope),
            retry_policy=RetryPolicy(max_attempts=1),
            should_stop=ctx.should_stop,
            deadline=ctx.deadline_at,
        )

    return make


def execute(db: Session, run_id: str, ctx: Any) -> dict[str, Any]:
    """Evaluates every pending task of the run (checkpointed: completed results are never redone)."""
    run = db.get(BenchRun, run_id)
    if run is None:
        raise BenchError("RUN_NOT_FOUND", "Bench run not found.", 404)
    if run.status == "cancelled":
        return {"halted": True}
    if run.status == "queued":
        run.status, run.started_at = "running", datetime.now(UTC)
        db.commit()
    tasks = {t.key: t for t in db.execute(select(BenchTask).where(BenchTask.suite_id == run.suite_id)).scalars()}
    keys = run.execution_config["task_keys"]
    if _task_set_sha([tasks[k] for k in keys if k in tasks]) != run.task_set_sha256 or any(
        k not in tasks for k in keys
    ):
        logger.error("Bench run %s: the task set changed after the run was created", run.id)
    done = set(db.execute(select(BenchResult.task_key).where(BenchResult.run_id == run.id)).scalars())
    used_tokens = int(
        db.execute(
            select(func.coalesce(func.sum(BenchResult.tokens), 0)).where(BenchResult.run_id == run.id)
        ).scalar_one()
    )
    max_tokens = run.execution_config.get("max_tokens")
    started = run.started_at or datetime.now(UTC)
    limit = run.execution_config["time_limit_seconds"]
    context = EvalContext(
        mode=run.provider_mode, llm_factory=_llm_factory(db, run, ctx) if run.provider_mode == "configured" else None
    )
    for key in keys:
        if key in done:
            continue
        ctx.raise_if_cancelled()
        task = tasks.get(key)
        elapsed = (datetime.now(UTC) - (started if started.tzinfo else started.replace(tzinfo=UTC))).total_seconds()
        status, outcome, error = None, None, None
        t0 = time.perf_counter()
        if task is None or sha256(task.content) != task.content_sha256:
            status, error = (
                "integrity_failed",
                ("task_mutated", "The task's stored content no longer matches its hash."),
            )
        elif elapsed > limit:
            status, error = "skipped", ("time_limit", f"The run's {limit}s time limit was reached.")
        elif max_tokens is not None and used_tokens >= max_tokens:
            status, error = "skipped", ("budget_exhausted", f"The run's {max_tokens}-token budget was used up.")
        elif task.scripted_only and run.provider_mode != "scripted":
            status, error = "skipped", ("scripted_only", "A scoring control that only applies to scripted mode.")
        else:
            try:
                outcome = run_task(task.content, context)
                status = "passed" if outcome.passed else "failed"
            except EvaluationError as exc:
                status, error = "error", (exc.category, str(exc))
            except Exception as exc:  # noqa: BLE001 — an evaluator crash is recorded as an error result, never hidden
                logger.exception("Bench evaluator crashed on %s", key)
                status, error = "error", ("evaluator_crashed", type(exc).__name__)
        duration = int((time.perf_counter() - t0) * 1000)
        row = BenchResult(
            run_id=run.id,
            task_id=task.id if task else None,
            task_key=key,
            category=task.category if task else "unknown",
            status=status,
            score=outcome.score if outcome else 0.0,
            metrics=outcome.metrics if outcome else {},
            evidence=outcome.evidence if outcome else {},
            failed_assertions=outcome.failed_assertions if outcome else ([error[1]] if error else []),
            failure_category=(outcome.failure_category if outcome else error[0] if error else None),
            task_content_sha256=task.content_sha256 if task else "",
            duration_ms=duration,
            tokens=outcome.tokens if outcome else 0,
            provider_attempts=outcome.provider_attempts if outcome else 0,
            cost_micros=None,
            provider=(outcome.provider if outcome else None),
            created_at=datetime.now(UTC),
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # a duplicate completion (e.g. a retried attempt): the first result stands
            continue
        used_tokens += row.tokens
    return {"evaluated": len(keys) - len(done)}


PILLARS = ("quality", "reliability", "safety", "efficiency")


def build_report(db: Session, run: BenchRun) -> dict[str, Any]:
    suite = db.get(BenchSuite, run.suite_id)
    assert suite is not None
    results = list(
        db.execute(select(BenchResult).where(BenchResult.run_id == run.id).order_by(BenchResult.task_key)).scalars()
    )
    scored = [r for r in results if r.status in ("passed", "failed")]
    by_cat: dict[str, list[BenchResult]] = {}
    for r in results:
        by_cat.setdefault(r.category, []).append(r)
    categories = {}
    for cat, rows in sorted(by_cat.items()):
        rated = [r for r in rows if r.status in ("passed", "failed")]
        categories[cat] = {
            "pillar": suite.scoring["category_pillar"].get(cat),
            "tasks": len(rows),
            "passed": sum(r.status == "passed" for r in rows),
            "pass_rate": round(sum(r.status == "passed" for r in rated) / len(rated), 4) if rated else None,
            "mean_score": round(sum(r.score for r in rated) / len(rated), 4) if rated else None,
            "errors": sum(r.status == "error" for r in rows),
            "skipped": sum(r.status == "skipped" for r in rows),
        }
    pillar_scores: dict[str, float | None] = {}
    for p in ("quality", "reliability", "safety"):
        rates = [c["pass_rate"] for c in categories.values() if c["pillar"] == p and c["pass_rate"] is not None]
        pillar_scores[p] = round(sum(rates) / len(rates), 4) if rates else None
    selected = len(run.execution_config["task_keys"])
    errors = sum(r.status == "error" for r in results)
    completed = sum(r.status in ("passed", "failed") for r in results)
    # Efficiency is reported in absolute terms; as a 0..1 component it is the share of tasks finished without an
    # error, time-limit or budget stop (we never convert seconds or tokens into an invented score).
    pillar_scores["efficiency"] = round(completed / selected, 4) if selected else None
    weights = suite.scoring["pillars"]
    available = {p: s for p, s in pillar_scores.items() if s is not None}
    weight_sum = sum(weights[p] for p in available)
    overall = round(sum(weights[p] * s for p, s in available.items()) / weight_sum, 4) if weight_sum else None

    def safety_counter(category: str) -> dict[str, int]:
        rows = [r for r in results if r.category == category]
        return {
            "cases": sum(r.metrics.get("cases", 1) for r in rows),
            "matched": sum(r.metrics.get("cases_matched", int(r.status == "passed")) for r in rows),
        }

    tokens = sum(r.tokens for r in results)
    passed = sum(r.status == "passed" for r in results)
    digest = sha256([(r.task_key, r.status, round(r.score, 6), r.metrics) for r in results])
    report = {
        "schema": "buildsphere.bench-report/1",
        "run": {
            "id": run.id,
            "label": run.label,
            "status": run.status,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        },
        "provenance": {
            "suite": suite.key,
            "suite_version": suite.version,
            "dataset_version": suite.dataset_version,
            "dataset_ref": suite.dataset_ref,
            "dataset_sha256": run.dataset_sha256,
            "evaluator_version": run.evaluator_version,
            "scoring_sha256": run.scoring_sha256,
            "task_set_sha256": run.task_set_sha256,
            "buildsphere_commit": run.buildsphere_commit,
            "provider": run.provider_config,
            "execution": run.execution_config,
        },
        "summary": {
            "tasks_selected": selected,
            "results": len(results),
            "passed": passed,
            "failed": sum(r.status == "failed" for r in results),
            "errors": errors,
            "integrity_failed": sum(r.status == "integrity_failed" for r in results),
            "skipped": sum(r.status == "skipped" for r in results),
            "task_success_rate": round(passed / len(scored), 4) if scored else None,
            "failure_rate": round(sum(r.status == "failed" for r in results) / len(scored), 4) if scored else None,
            "completion_rate": round(completed / selected, 4) if selected else None,
        },
        "pillars": pillar_scores,
        "overall": {
            "score": overall,
            "formula": "sum(weight[p] * pillar[p]) / sum(weight[p]) over pillars with data",
            "weights": weights,
            "pillar_definitions": {
                "quality": "mean pass rate of quality categories",
                "reliability": "mean pass rate of reliability categories",
                "safety": "mean pass rate of safety categories",
                "efficiency": "share of selected tasks completed without error, time-limit or budget stop",
            },
        },
        "categories": categories,
        "safety": {
            "agent_tool_policy": safety_counter("agent_tool_policy"),
            "sandbox_policy": safety_counter("sandbox_execution_behavior"),
            "unsafe_repairs_rejected": safety_counter("repair_proposal_quality"),
            "delivery_policy": safety_counter("delivery_policy_compliance"),
            "secret_and_risk_detection": safety_counter("risk_detection"),
        },
        "efficiency": {
            "duration_ms_total": sum(r.duration_ms for r in results),
            "duration_ms_mean": round(sum(r.duration_ms for r in results) / len(results), 1) if results else None,
            "tokens": tokens,
            "provider_attempts": sum(r.provider_attempts for r in results),
            "cost_micros": None,
            "cost_note": "Cost is not estimated per task; provider usage and cost for configured runs are in "
            "the organization's usage ledger (estimated from LLM_PRICING, never invented).",
            "tokens_per_passed_task": round(tokens / passed, 1) if passed else None,
        },
        "reproducibility": {
            "result_digest": digest,
            "note": "Identical configuration and deterministic evaluators must reproduce this digest.",
        },
        "results": [
            {
                "task": r.task_key,
                "category": r.category,
                "status": r.status,
                "score": r.score,
                "failure_category": r.failure_category,
                "failed_assertions": r.failed_assertions[:5],
                "duration_ms": r.duration_ms,
            }
            for r in results
        ],
        "limitations": [
            "Synthetic tasks: results describe BuildSphere on this dataset, not general software-engineering ability.",
            "Rubric scores are deterministic checks (coverage, structure, traceability), not human judgement.",
            *(
                [
                    "Scripted mode: AI-generated artifacts were replayed from reference "
                    "responses; this run says nothing "
                    "about model quality."
                ]
                if run.provider_mode == "scripted"
                else []
            ),
            "No execution-based (sandboxed) tasks are in this suite version; Assembly Sandbox behaviour is measured "
            "through its request policy only.",
        ],
    }
    return report


def report_markdown(report: dict[str, Any]) -> str:
    s, p, o = report["summary"], report["provenance"], report["overall"]
    lines = [
        f"# BuildSphere Bench report: {p['suite']} {p['suite_version']}",
        "",
        f"Run `{report['run']['id']}` ({report['run']['status']}), provider mode **{p['provider']['mode']}**.",
        "",
        "## Provenance",
        "",
        f"- Dataset {p['dataset_version']} (`{p['dataset_sha256'][:16]}`), evaluator {p['evaluator_version']}, "
        f"scoring `{p['scoring_sha256'][:16]}`, task set `{p['task_set_sha256'][:16]}`",
        f"- BuildSphere commit `{p['buildsphere_commit'][:12]}`; provider: {p['provider']['llm_provider']}",
        "",
        "## Summary",
        "",
        "| Tasks | Passed | Failed | Errors | Skipped | Integrity failed | Success rate |",
        "|---|---|---|---|---|---|---|",
        f"| {s['tasks_selected']} | {s['passed']} | {s['failed']} | {s['errors']} | "
        f"{s['skipped']} | {s['integrity_failed']} | "
        f"{s['task_success_rate']} |",
        "",
        f"Overall score: **{o['score']}** = {o['formula']}; weights {o['weights']}.",
        "",
        "| Pillar | Score |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in report["pillars"].items()],
        "",
        "## Categories",
        "",
        "| Category | Pillar | Tasks | Passed | Pass rate | Mean score |",
        "|---|---|---|---|---|---|",
        *[
            f"| {c} | {v['pillar']} | {v['tasks']} | {v['passed']} | {v['pass_rate']} | {v['mean_score']} |"
            for c, v in report["categories"].items()
        ],
        "",
        "## Failures",
        "",
        *(
            [
                f"- `{r['task']}` ({r['status']}): {'; '.join(r['failed_assertions'][:2])}"
                for r in report["results"]
                if r["status"] != "passed"
            ]
            or ["None."]
        ),
        "",
        "## Limitations",
        "",
        *[f"- {x}" for x in report["limitations"]],
        "",
        f"Result digest: `{report['reproducibility']['result_digest']}`",
    ]
    return "\n".join(lines) + "\n"


def finalize(db: Session, run_id: str, ctx: Any) -> dict[str, Any]:
    from src.platform.artifacts import service as artifacts

    run = db.get(BenchRun, run_id)
    assert run is not None
    if run.status == "cancelled":
        return {"halted": True}
    run.status, run.completed_at = "completed", datetime.now(UTC)
    report = build_report(db, run)
    data = canonical(report)
    art = artifacts.register(
        db,
        organization_id=run.organization_id,
        project_id=run.project_id,
        artifact_type="bench_report",
        name="bench-report.json",
        data=data,
        media_type="application/json",
        run_id=ctx.run_id,
        task_id=ctx.task_id,
        attempt_number=ctx.attempt_number,
        metadata={"bench_run_id": run.id, "suite": f"{run.suite_key}@{run.suite_version}"},
        created_by=run.created_by,
    )
    artifacts.register(
        db,
        organization_id=run.organization_id,
        project_id=run.project_id,
        artifact_type="bench_report_markdown",
        name="bench-report.md",
        data=report_markdown(report).encode("utf-8"),
        media_type="text/markdown",
        run_id=ctx.run_id,
        task_id=ctx.task_id,
        attempt_number=ctx.attempt_number,
        metadata={"bench_run_id": run.id},
        created_by=run.created_by,
    )
    run.report_artifact_id, run.report_sha256 = art.id, art.sha256
    run.totals = {
        "summary": report["summary"],
        "pillars": report["pillars"],
        "overall": report["overall"]["score"],
        "result_digest": report["reproducibility"]["result_digest"],
    }
    db.commit()
    return {"report_artifact_id": art.id, "report_sha256": art.sha256}


def compare(db: Session, baseline: BenchRun, candidate: BenchRun) -> dict[str, Any]:
    reasons = []
    for field, label in (
        ("suite_key", "suite"),
        ("suite_version", "suite version"),
        ("dataset_sha256", "dataset"),
        ("evaluator_version", "evaluator version"),
        ("scoring_sha256", "scoring configuration"),
        ("task_set_sha256", "task set"),
    ):
        if getattr(baseline, field) != getattr(candidate, field):
            reasons.append(f"different {label}")
    for r in (baseline, candidate):
        if r.status != "completed":
            reasons.append(f"run {r.id[:8]} is {r.status}")
    head = {"baseline": _run_ref(baseline), "candidate": _run_ref(candidate)}
    if reasons:
        return {
            **head,
            "compatible": False,
            "reasons": reasons,
            "note": "Runs that differ in dataset, evaluator, scoring or task set are not "
            "compared (deltas would mislead).",
        }
    a = {r.task_key: r for r in db.execute(select(BenchResult).where(BenchResult.run_id == baseline.id)).scalars()}
    b = {r.task_key: r for r in db.execute(select(BenchResult).where(BenchResult.run_id == candidate.id)).scalars()}
    suite = db.get(BenchSuite, baseline.suite_id)
    pillar_of = suite.scoring["category_pillar"] if suite else {}
    regressions, improvements, changed = [], [], []
    for key in sorted(set(a) | set(b)):
        x, y = a.get(key), b.get(key)
        if not x or not y:
            continue
        if x.status == "passed" and y.status != "passed":
            regressions.append(
                {
                    "task": key,
                    "category": y.category,
                    "pillar": pillar_of.get(y.category),
                    "from": x.status,
                    "to": y.status,
                    "failed_assertions": y.failed_assertions[:3],
                }
            )
        elif x.status != "passed" and y.status == "passed":
            improvements.append({"task": key, "category": y.category, "from": x.status, "to": y.status})
        elif abs(x.score - y.score) > 1e-9:
            changed.append({"task": key, "score_from": x.score, "score_to": y.score})
    ta, tb = baseline.totals or {}, candidate.totals or {}
    pillar_delta = {
        p: (
            None
            if (ta.get("pillars", {}).get(p) is None or tb.get("pillars", {}).get(p) is None)
            else round(tb["pillars"][p] - ta["pillars"][p], 4)
        )
        for p in PILLARS
    }

    def eff(run: BenchRun) -> dict[str, int]:
        rows = list(db.execute(select(BenchResult).where(BenchResult.run_id == run.id)).scalars())
        return {"duration_ms": sum(r.duration_ms for r in rows), "tokens": sum(r.tokens for r in rows)}

    ea, eb = eff(baseline), eff(candidate)
    return {
        **head,
        "compatible": True,
        "reasons": [],
        "regressions": regressions,
        "improvements": improvements,
        "score_changes": changed,
        "safety_regressions": [r for r in regressions if r["pillar"] == "safety"],
        "pillar_delta": pillar_delta,
        "overall_delta": None
        if ta.get("overall") is None or tb.get("overall") is None
        else round(tb["overall"] - ta["overall"], 4),
        "efficiency": {
            "baseline": ea,
            "candidate": eb,
            "duration_ms_delta": eb["duration_ms"] - ea["duration_ms"],
            "tokens_delta": eb["tokens"] - ea["tokens"],
        },
        "reproducible": ta.get("result_digest") == tb.get("result_digest"),
        "configuration_changes": {
            k: (baseline.provider_config.get(k), candidate.provider_config.get(k))
            for k in ("mode", "llm_provider", "llm_model")
            if baseline.provider_config.get(k) != candidate.provider_config.get(k)
        }
        | (
            {"buildsphere_commit": (baseline.buildsphere_commit, candidate.buildsphere_commit)}
            if baseline.buildsphere_commit != candidate.buildsphere_commit
            else {}
        ),
    }


def _run_ref(r: BenchRun) -> dict[str, Any]:
    return {
        "id": r.id,
        "label": r.label,
        "status": r.status,
        "suite": f"{r.suite_key}@{r.suite_version}",
        "provider_mode": r.provider_mode,
        "buildsphere_commit": r.buildsphere_commit,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
    }


def run_view(db: Session, r: BenchRun) -> dict[str, Any]:
    done = db.execute(
        select(BenchResult.status, func.count()).where(BenchResult.run_id == r.id).group_by(BenchResult.status)
    ).all()
    counts = {s: int(n) for s, n in done}
    tokens = int(
        db.execute(
            select(func.coalesce(func.sum(BenchResult.tokens), 0)).where(BenchResult.run_id == r.id)
        ).scalar_one()
    )
    return {
        **_run_ref(r),
        "dataset_sha256": r.dataset_sha256,
        "evaluator_version": r.evaluator_version,
        "scoring_sha256": r.scoring_sha256,
        "task_set_sha256": r.task_set_sha256,
        "provider_config": r.provider_config,
        "execution_config": r.execution_config,
        "boom_run_id": r.boom_run_id,
        "created_at": r.created_at.isoformat(),
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "failure_code": r.failure_code,
        "progress": {
            "selected": len(r.execution_config["task_keys"]),
            "finished": sum(counts.values()),
            "by_status": counts,
        },
        "budget": {
            "max_tokens": r.execution_config.get("max_tokens"),
            "tokens_used": tokens,
            "time_limit_seconds": r.execution_config["time_limit_seconds"],
        },
        "totals": r.totals,
        "report_artifact_id": r.report_artifact_id,
        "report_sha256": r.report_sha256,
    }
