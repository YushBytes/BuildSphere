"""Read-only correlation of scoped, integrity-checked project evidence."""

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

from sqlalchemy import select

from src.platform.artifacts import service as artifacts
from src.project_intel.backend_testing_models import BackendTestingRun
from src.project_intel.models import Finding, ProjectAnalysis, SnapshotFile
from src.project_intel.preview_models import PreviewSession
from src.project_intel.source import read_source, verified_content
from src.project_intel.testing_models import UserTestingSession
from src.quality.models import QualityEvidence, QualityFinding, QualityReport, QualityRun
from src.quality.secrets import redact
from src.recovery.models import RecoveryCase
from src.sandbox.backend_contracts import resource_allowed
from src.sandbox.backend_discovery import from_source
from src.sandbox.insights_contracts import FEATURES, digest
from src.sandbox.preview import PreviewRuntime


def safe(value):
    return json.loads(redact(json.dumps(value, ensure_ascii=True, default=str)))


def verify_artifact(db, project, artifact_id, expected=None):
    artifact = artifacts.get_for_project(db, project.id, artifact_id)
    if (
        not artifact
        or artifact.organization_id != project.organization_id
        or (expected and artifact.sha256 != expected)
    ):
        raise ValueError("Evidence artifact is unavailable or outside this project")
    if artifact.size_bytes > 1100000:
        raise ValueError("Evidence exceeds the inspection budget")
    return artifact, artifacts.read(db, artifact).data


def verify_entry(db, project, version, entry):
    if entry["version_id"] != version:
        raise ValueError("Evidence version mismatch")
    if entry["proof"]:
        verify_artifact(db, project, entry["proof"]["artifact_id"], entry["proof"]["sha256"])
    source = entry.get("source") or {}
    if source.get("sha256"):
        record, _ = read_source(db, project, version, source["path"])
        if record.sha256 != source["sha256"]:
            raise ValueError("Immutable source identity mismatch")


def collect(db, project, user, snapshot, capture_logs=False):
    version = snapshot.id
    evidence: list[dict] = []
    problems: list[dict] = []
    coverage: dict[str, dict] = {feature: {"status": "missing", "records": 0, "limits": []} for feature in FEATURES}

    def add(feature, reference, category, summary, data, link, *, resource=None, source=None, outcome=None, proof=None):
        if len(evidence) >= 160 or coverage[feature]["records"] >= 32:
            coverage[feature]["limits"].append("The 160-record shared capture budget was reached")
            return None
        item = safe(
            {
                "id": "ev-" + digest([feature, reference, data])[:24],
                "feature": feature,
                "reference": reference,
                "version_id": version,
                "category": category,
                "summary": str(summary)[:240],
                "data": data,
                "link": link,
                "resource": resource,
                "source": source,
                "outcome": outcome,
                "proof": proof,
                "captured_at": datetime.now(UTC).isoformat(),
            }
        )
        evidence.append(item)
        coverage[feature]["records"] += 1
        coverage[feature]["status"] = "observed"
        return item

    def problem(
        key, title, expected, item, *, severity="medium", category="reliability", handoff=None, comparable=None
    ):
        if item:
            if item["outcome"] is False and item["feature"] == "api":
                failed = [check["kind"] for check in item["data"].get("assertions", []) if not check["passed"]]
                checks = ", ".join(failed[:2]) or "transport"
                resource = item["resource"]
                title = f"{resource['method']} {resource['path']}: {checks} expectation failed"
            elif item["outcome"] is False and item["feature"] == "browser":
                title = "Browser expectation not observed: " + str(expected)[:130]
            problems.append(
                {
                    "key": key,
                    "title": str(title)[:240],
                    "expected": str(expected)[:500],
                    "evidence_id": item["id"],
                    "severity": severity,
                    "category": category,
                    "handoff": handoff,
                    "comparable": comparable,
                }
            )

    def limited(feature, reason):
        coverage[feature]["limits"].append(reason)

    # This reuses verified immutable source reads and bounded AST/route extraction.
    source = from_source(db, project, version)
    inventory = {
        file.path: file
        for file in db.scalars(select(SnapshotFile).where(SnapshotFile.snapshot_id == version).limit(401))
    }
    verified_files = []
    for file in list(inventory.values())[:24]:
        try:
            verified_content(project, file)
            verified_files.append({"path": file.path, "sha256": file.sha256, "language": file.language})
        except Exception:
            continue
    if verified_files:
        add(
            "source",
            "inventory:" + snapshot.manifest_sha256,
            "source-confirmed",
            "Verified immutable source inventory",
            {
                "files": verified_files,
                "file_count": snapshot.file_count,
                "commit_sha": snapshot.commit_sha,
                "ref": snapshot.ref,
                "qualification": "Bounded verified inventory, not complete source or test coverage",
            },
            f"/projects/{project.id}/code?version={version}",
        )
    for route in source["endpoints"]:
        add(
            "source",
            f"{route['source']['path']}:{route['source']['line']}:{route['method']}:{route['path']}",
            "source-confirmed",
            f"{route['method']} {route['path']} declared in source",
            route,
            f"/projects/{project.id}/code?" + urlencode({"version": version, "path": route["source"]["path"]}),
            resource={"method": route["method"], "path": route["path"]},
            source=route["source"],
        )
    if not source["source_complete"]:
        limited("source", "Source route discovery was bounded or partial")
    analysis = db.scalar(
        select(ProjectAnalysis)
        .where(
            ProjectAnalysis.snapshot_id == version,
            ProjectAnalysis.project_id == project.id,
            ProjectAnalysis.organization_id == project.organization_id,
            ProjectAnalysis.status == "ready",
        )
        .order_by(ProjectAnalysis.completed_at.desc())
    )
    if analysis:
        add(
            "source",
            analysis.id,
            "source-confirmed",
            "Immutable architecture analysis",
            {"analysis_id": analysis.id, "stats": analysis.stats},
            f"/projects/{project.id}/xray?analysis={analysis.id}",
        )
        for finding in db.scalars(select(Finding).where(Finding.analysis_id == analysis.id).limit(41)):
            if len(problems) >= 40:
                limited("source", "Finding budget reached")
                break
            paths = [entry.get("path") for entry in finding.evidence if isinstance(entry, dict) and entry.get("path")]
            path = next((path for path in paths if path in inventory), None)
            if not path:
                limited("source", "A static finding lacked a verifiable source locator")
                continue
            try:
                verified_content(project, inventory[path])
            except Exception:
                limited("source", "Static source evidence could not be verified")
                continue
            item = add(
                "source",
                finding.finding_id,
                "source-confirmed",
                finding.title,
                {
                    "rule": finding.rule,
                    "description": finding.description[:800],
                    "recommendation": finding.recommendation[:500],
                    "qualification": "Static observation; runtime impact and exploitability are not established",
                },
                f"/projects/{project.id}/code?" + urlencode({"version": version, "path": path}),
                source={"path": path, "sha256": inventory[path].sha256},
            )
            problem(
                ["source", finding.rule, path, finding.title],
                finding.title,
                finding.recommendation,
                item,
                severity="medium",
                category="security" if finding.category == "security" else "maintainability",
            )
    else:
        limited("source", "No ready architecture analysis exists for this exact version")

    models: list[tuple[str, Any]] = [("api", BackendTestingRun), ("browser", UserTestingSession)]
    for feature, model in models:
        attempts = 0
        rows = list(
            db.scalars(
                select(model)
                .where(
                    model.project_id == project.id,
                    model.owner_id == user.id,
                    model.status.in_(["passed", "failed", "cancelled"]),
                )
                .order_by(model.created_at.desc())
                .limit(33)
            )
        )
        if len(rows) > 32:
            limited(feature, "Only the newest 32 sessions were inspected")
        for run in rows[:32]:
            if run.target.get("version_id") != version or run.target.get("kind") != "preview":
                continue
            for record in run.evidence:
                if attempts >= 48 or coverage[feature]["records"] >= 32:
                    limited(feature, "Bounded inspection of 48 candidate records / 32 retained observations")
                    break
                if feature == "browser" and record.get("phase") != "execution":
                    continue
                attempts += 1
                try:
                    if feature == "api":
                        artifact, raw = verify_artifact(db, project, record["artifact_id"], record["sha256"])
                        expected = {key: value for key, value in record.items() if key not in {"artifact_id", "sha256"}}
                        if (
                            json.loads(raw) != expected
                            or artifact.metadata_json.get("version_id") != version
                            or artifact.metadata_json.get("experiment") != run.id
                        ):
                            raise ValueError("Mismatched API proof")
                    else:
                        verify_artifact(db, project, record["artifact_id"], record["sha256"])
                        artifact, raw = verify_artifact(
                            db, project, record["structured_artifact_id"], record["structured_sha256"]
                        )
                        expected = {
                            key: value
                            for key, value in record.items()
                            if key not in {"structured_artifact_id", "structured_sha256"}
                        }
                        if (
                            json.loads(raw) != expected
                            or artifact.metadata_json.get("version_id") != version
                            or artifact.metadata_json.get("testing_session") != run.id
                        ):
                            raise ValueError("Mismatched browser proof")
                except Exception:
                    limited(feature, "A record lacked a valid structured integrity proof; it was excluded")
                    continue
                origin = f"{run.id}:{record['id']}"
                tool = "backend-testing" if feature == "api" else "user-testing"
                link = f"/projects/{project.id}/{tool}?session={run.id}"
                if feature == "api":
                    resource = {"method": record["method"], "path": record["path"]}
                    outcome = record["passed"]
                    data = {
                        key: record.get(key)
                        for key in [
                            "title",
                            "status",
                            "assertions",
                            "request_body",
                            "identity",
                            "http_duration_ms",
                            "error",
                            "measured_at",
                        ]
                    }
                    data["preview_run_id"] = run.target.get("preview_run_id")
                    signature = [
                        record["method"],
                        record["path"],
                        record.get("identity"),
                        record.get("request_body"),
                        [
                            {key: check.get(key) for key in ["kind", "pointer", "expected"]}
                            for check in record["assertions"]
                        ],
                    ]
                    expected_behavior = "; ".join(
                        str({key: check.get(key) for key in ["kind", "pointer", "expected"]})
                        for check in record["assertions"]
                    )
                    category = (
                        run.plan.get("steps", [])[record["step"] - 1].get("category", "reliability")
                        if record.get("step")
                        else "reliability"
                    )
                    handoff = {"tool": "backend-testing", "run_id": run.id}
                else:
                    step = record.get("attempted_step") or {}
                    resource = None
                    outcome = record.get("assertion")
                    data = {
                        key: record.get(key)
                        for key in [
                            "title",
                            "assertion",
                            "error",
                            "duration_ms",
                            "path",
                            "accessibility",
                            "console",
                            "network",
                            "limits",
                            "measured_at",
                        ]
                    }
                    data["network"] = (data.get("network") or [])[:24]
                    data["console"] = (data.get("console") or [])[:12]
                    data["qualification"] = (
                        "Independent isolated browser session; state may differ from other preview/API runs"
                    )
                    signature = [
                        {key: step.get(key) for key in ["action", "role", "name", "value", "assertion", "expected"]},
                        run.target.get("viewport"),
                        record.get("path"),
                    ]
                    expected_behavior = str(step.get("expected", "Reviewed browser assertion"))
                    category = "usability"
                    handoff = {"tool": "user-testing", "run_id": run.id}
                environment = record.get("comparison_environment")
                data["finding_fingerprint"] = digest([feature, signature])
                variable_checks = {"openapi_schema", "latency_ms", "schema"}
                error = record.get("error")
                measured_assertion = error is None or (
                    feature == "browser"
                    and outcome is False
                    and (record.get("attempted_step") or {}).get("action") == "assert"
                    and isinstance(error, str)
                    and error.startswith("TimeoutError:")
                )
                if (
                    environment
                    and measured_assertion
                    and run.plan_hash
                    and not any(check.get("kind") in variable_checks for check in record.get("assertions", []))
                ):
                    data["cross_version_conditions"] = digest(
                        [
                            environment,
                            run.plan_hash,
                            run.target.get("allowed_paths", []),
                            run.target.get("allowed_methods", []),
                            getattr(run, "repeats", 1),
                        ]
                    )
                item = add(
                    feature,
                    origin,
                    "deterministically-tested",
                    data.get("title") or f"{feature} evidence",
                    data,
                    link,
                    resource=resource,
                    outcome=outcome,
                    proof={"artifact_id": artifact.id, "sha256": artifact.sha256},
                )
                comparison = digest(
                    [
                        signature,
                        run.target.get("preview_run_id"),
                        run.target.get("credentials", {}),
                        run.plan_hash
                        if feature == "browser"
                        else [
                            {key: value for key, value in step.items() if key != "title"}
                            for step in run.plan.get("steps", [])[: record.get("step", 1)]
                        ],
                    ]
                )
                # A passing counterpart is retained too: mixed outcomes cannot disappear into a deduplicated warning.
                if outcome is not None:
                    problem(
                        [feature, signature],
                        data.get("title") or "Reviewed assertion",
                        expected_behavior,
                        item,
                        severity="high" if category in {"security", "authentication", "ownership"} else "medium",
                        category=category,
                        handoff=handoff,
                        comparable=comparison,
                    )

    current = db.get(PreviewSession, project.id)
    if current and current.owner_id == user.id and current.version_id == version:
        data = {key: getattr(current, key) for key in ["run_id", "stage", "stack", "health_status", "reason"]}
        data["qualification"] = "Recorded lifecycle metadata, not a new health probe or internal trace"
        item = add(
            "runtime",
            current.run_id,
            "runtime-observed",
            "Recorded private preview state",
            data,
            f"/projects/{project.id}/preview?version={version}",
            outcome=None,
        )
        if current.stage in {"failed", "cleanup_pending", "unavailable"}:
            problem(
                ["runtime", current.stack, current.stage],
                "Private preview requires attention",
                "A healthy isolated runtime with confirmed cleanup",
                item,
                severity="high",
            )
        if capture_logs:
            try:
                runtime = PreviewRuntime.configured()
                runtime.verify()
                if (
                    current.stage != "running"
                    or current.expires_at.replace(tzinfo=UTC) <= datetime.now(UTC)
                    or not runtime.running(current.run_id)
                ):
                    raise ValueError("No current isolated runtime")
                logs = redact(runtime.logs(current.run_id))[:4000]
                artifact = artifacts.register(
                    db,
                    organization_id=project.organization_id,
                    project_id=project.id,
                    artifact_type="insight_runtime_log",
                    name=f"insight-{current.run_id}.json",
                    data=json.dumps({"run_id": current.run_id, "version_id": version, "logs": logs}).encode(),
                    media_type="application/json",
                    created_by=user.id,
                    metadata={"version_id": version, "run_id": current.run_id},
                )
                add(
                    "runtime",
                    current.run_id + ":logs:" + artifact.sha256,
                    "runtime-observed",
                    "Captured redacted runtime logs",
                    {
                        "logs": logs,
                        "qualification": "Log lines are observations, not internal traces or proof of root cause",
                    },
                    f"/projects/{project.id}/preview?version={version}",
                    proof={"artifact_id": artifact.id, "sha256": artifact.sha256},
                )
            except Exception:
                limited("runtime", "Current gVisor runtime logs were unavailable; no logs were invented")
        else:
            limited("runtime", "Recorded state only; runtime log capture was not requested")

    qualities = list(
        db.scalars(
            select(QualityRun)
            .where(
                QualityRun.project_id == project.id,
                QualityRun.organization_id == project.organization_id,
                QualityRun.snapshot_id == version,
                QualityRun.input_kind == "snapshot",
            )
            .order_by(QualityRun.created_at.desc())
            .limit(17)
        )
    )
    quality_attempts = 0
    for quality in qualities[:16]:
        gate_item = None
        specific = 0
        report_findings = {}
        if quality.status != "completed":
            limited("quality", "A verification run is incomplete")
        report = db.scalar(
            select(QualityReport)
            .where(
                QualityReport.quality_run_id == quality.id,
                QualityReport.project_id == project.id,
                QualityReport.format == "json",
            )
            .order_by(QualityReport.created_at.desc())
        )
        if report:
            try:
                artifact, raw = verify_artifact(db, project, report.artifact_id, report.sha256)
                report_doc = json.loads(raw)
                if (
                    artifact.metadata_json.get("quality_run_id") != quality.id
                    or artifact.metadata_json.get("revision_sha256") != quality.revision_sha256
                    or report_doc.get("run", {}).get("id") != quality.id
                    or report_doc.get("run", {}).get("project_id") != project.id
                    or report_doc.get("run", {}).get("organization_id") != project.organization_id
                    or (report_doc.get("gate") or {}).get("outcome") != quality.gate_outcome
                ):
                    raise ValueError("Quality report identity mismatch")
                report_findings = {entry["id"]: entry for entry in report_doc.get("findings", [])[:2000]}
                item = add(
                    "quality",
                    quality.id,
                    "deterministically-tested",
                    "Recorded Quality verification gate",
                    {
                        "quality_run_id": quality.id,
                        "gate": quality.gate_outcome,
                        "status": quality.status,
                        "profile": quality.profile_id,
                        "revision": quality.revision_sha256,
                        "qualification": "This curated gate is not production release certification",
                    },
                    f"/projects/{project.id}/quality/{quality.id}",
                    proof={"artifact_id": artifact.id, "sha256": artifact.sha256},
                )
                gate_item = item
            except Exception:
                limited("quality", "The Quality report integrity proof was unavailable")
        for finding in db.scalars(
            select(QualityFinding)
            .where(QualityFinding.quality_run_id == quality.id, QualityFinding.project_id == project.id)
            .limit(41)
        ):
            quality_attempts += 1
            if coverage["quality"]["records"] >= 32 or quality_attempts > 48:
                limited("quality", "The 32-finding verification budget was reached")
                break
            retained_finding = report_findings.get(finding.id)
            if not retained_finding or any(
                retained_finding.get(key) != getattr(finding, key)
                for key in ["fingerprint", "rule", "kind", "title", "path", "evidence_ids"]
            ):
                limited("quality", "A finding did not match its version-scoped Quality report")
                continue
            proofs = []
            for eid in finding.evidence_ids[:8]:
                proof = db.get(QualityEvidence, eid)
                if (
                    not proof
                    or proof.quality_run_id != quality.id
                    or proof.project_id != project.id
                    or not proof.artifact_id
                ):
                    continue
                try:
                    artifact, raw = verify_artifact(db, project, proof.artifact_id, proof.sha256)
                    proofs.append({"artifact_id": artifact.id, "sha256": artifact.sha256})
                    break
                except Exception:
                    continue
            if not proofs:
                limited("quality", "A Quality finding lacked accessible verified evidence")
                continue
            item = add(
                "quality",
                finding.id,
                {
                    "static_indicator": "source-confirmed",
                    "policy_violation": "source-confirmed",
                    "tool_result": "deterministically-tested",
                    "scanner_result": "source-confirmed",
                    "heuristic": "AI-inferred",
                }.get(finding.kind, "unverified"),
                finding.title,
                {
                    "description": finding.description[:800],
                    "rule": finding.rule,
                    "fingerprint": finding.fingerprint,
                    "revision": quality.revision_sha256,
                    "quality_run_id": quality.id,
                    "gate": quality.gate_outcome,
                    "recommendation": finding.recommendation[:500],
                    "proofs": proofs,
                },
                f"/projects/{project.id}/quality/{quality.id}",
                source={"path": finding.path} if finding.path else None,
                proof=proofs[0],
            )
            specific += int(item is not None)
            source_key = ["source", finding.rule, finding.path, finding.title]
            identity = (
                source_key
                if any(entry["key"] == source_key for entry in problems)
                else [
                    "quality",
                    finding.fingerprint,
                ]
            )
            problem(
                identity,
                finding.title,
                finding.recommendation,
                item,
                severity="high" if finding.severity in {"critical", "high", "error"} else "medium",
                category=finding.category,
            )
        if not specific and gate_item and str(quality.gate_outcome).lower() in {"fail", "blocked"}:
            problem(
                ["quality-gate", quality.profile_id],
                "Quality verification gate did not pass",
                "Required curated checks satisfy the recorded profile",
                gate_item,
                severity="high",
            )
        for case in db.scalars(
            select(RecoveryCase)
            .where(
                RecoveryCase.project_id == project.id,
                RecoveryCase.snapshot_id == version,
                RecoveryCase.quality_run_id == quality.id,
                RecoveryCase.base_revision_sha256 == quality.revision_sha256,
            )
            .limit(16)
        ):
            add(
                "recovery",
                case.id,
                "AI-inferred",
                "Historical recovery diagnosis; not a verified cause",
                {
                    "status": case.state,
                    "outcome": case.outcome,
                    "diagnosis": safe(case.diagnosis),
                    "quality_run_id": quality.id,
                    "fingerprints": case.target_fingerprints,
                    "revision": case.base_revision_sha256,
                    "qualification": "No proposal is executed and no source change proves resolution",
                },
                f"/projects/{project.id}/recovery/{case.id}",
            )
    if len(qualities) > 16:
        limited("quality", "Only the newest 16 immutable snapshot Quality runs were inspected")
    for feature in FEATURES:
        if coverage[feature]["limits"]:
            coverage[feature]["status"] = "partial"
    edges = []
    for entry in evidence:
        if entry["feature"] == "quality" and entry["data"].get("fingerprint"):
            for other in evidence:
                if (
                    other["feature"] == "recovery"
                    and entry["data"]["fingerprint"] in other["data"]["fingerprints"]
                    and entry["data"].get("quality_run_id") == other["data"]["quality_run_id"]
                ):
                    edges.append(
                        {
                            "source": entry["id"],
                            "target": other["id"],
                            "kind": "explicit finding reference; diagnosis remains inferred",
                            "category": "validated-association",
                        }
                    )
    # Exact method/path relationships are navigation associations, never causal traces.
    for item in evidence:
        if item["feature"] != "api" or not item["resource"]:
            continue
        for other in evidence:
            relation = None
            if (
                other["feature"] == "source"
                and other["resource"]
                and other["resource"]["method"] == item["resource"]["method"]
                and resource_allowed(urlsplit(item["resource"]["path"]).path, [other["resource"]["path"]])
            ):
                relation = "same declared resource"
            elif other["feature"] == "runtime" and other["reference"].split(":", 1)[0] == item["data"].get(
                "preview_run_id"
            ):
                relation = "same recorded preview instance; not an internal trace"
            elif other["feature"] == "browser":
                for event in other["data"].get("network") or []:
                    resource_path = urlsplit(event.get("url", "")).path
                    if (
                        resource_path == item["resource"]["path"]
                        and event.get("method", "GET") == item["resource"]["method"]
                    ):
                        relation = "same observed resource; not proof of causation"
            if relation:
                edges.append(
                    {"source": item["id"], "target": other["id"], "kind": relation, "category": "validated-association"}
                )
    return evidence, problems, edges[:240], coverage
