"""
API contract verification (Phase 7), static: route declarations from the
Phase 5 analyzers, OpenAPI documents in the source, and compatibility with a
baseline quality run. Every result says it comes from static analysis; no
endpoint was called.
"""

import json
import posixpath
import re
from typing import Any

from .contracts import finding

CHECK = "api_contract"
_PARAM = re.compile(r"\{[^}/]+\}|<(?:[^:>]+:)?[^>]+>|:[A-Za-z_]\w*")
_OPENAPI_NAMES = ("openapi.json", "swagger.json")
_OPENAPI_YAML = ("openapi.yaml", "openapi.yml", "swagger.yaml", "swagger.yml")
HTTP = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


def normalize_path(path: str) -> str:
    p = "/" + path.strip().lstrip("/")
    p = _PARAM.sub("{}", p)
    return p.rstrip("/") or "/"


def _refs(node: Any) -> list[str]:
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                out.append(v)
            else:
                out += _refs(v)
    elif isinstance(node, list):
        for v in node:
            out += _refs(v)
    return out


def _resolve(doc: dict[str, Any], ref: str) -> bool:
    if not ref.startswith("#/"):
        return True  # external references are not followed (reported in details)
    node: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def inventory(static: list[dict[str, Any]]) -> list[dict[str, Any]]:
    routes = []
    for f in static:
        for r in f.get("routes", []):
            routes.append(
                {
                    "method": str(r.get("method", "ANY")).upper(),
                    "path": r.get("path", ""),
                    "normalized": normalize_path(r.get("path", "")),
                    "handler": r.get("handler"),
                    "file": f["path"],
                    "line": r.get("line_start"),
                    "framework": r.get("framework"),
                    "request_model": r.get("request_model"),
                    "response_model": r.get("response_model"),
                    "prefix_resolved": r.get("prefix_resolved", True),
                }
            )
    return sorted(routes, key=lambda r: (r["normalized"], r["method"], r["file"], r["line"] or 0))


def scan(view: Any, static: list[dict[str, Any]], baseline: dict[str, Any] | None) -> dict[str, Any]:
    routes = inventory(static)
    classes = {s["name"] for f in static for s in f.get("symbols", []) if s.get("kind") == "class"}
    findings: list[dict[str, Any]] = []
    specs, unsupported_specs = [], []
    for path, text in sorted(view.texts.items()):
        name = posixpath.basename(path).lower()
        if name in _OPENAPI_YAML:
            unsupported_specs.append(path)
        elif name in _OPENAPI_NAMES:
            try:
                doc = json.loads(text)
            except ValueError:
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="api.openapi_invalid_json",
                        category="api",
                        severity="high",
                        confidence="high",
                        kind="policy_violation",
                        title="OpenAPI document is not valid JSON",
                        description=path,
                        path=path,
                        recommendation="Fix the document's syntax.",
                    )
                )
                continue
            specs.append((path, doc))

    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for r in routes:
        key = (r["method"], r["normalized"])
        if key in seen and (seen[key]["file"], seen[key]["handler"]) != (r["file"], r["handler"]):
            first = seen[key]
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="api.duplicate_route",
                    category="api",
                    severity="high",
                    confidence="medium",
                    kind="policy_violation",
                    title=f"Duplicate route {r['method']} {r['path']}",
                    description=f"Declared in {first['file']}:{first['line']} and {r['file']}:{r['line']}; one "
                    "definition shadows the other (router prefixes are resolved statically where possible).",
                    path=r["file"],
                    line_start=r["line"],
                    recommendation="Keep a single definition per method and path.",
                    evidence={"first": {"file": first["file"], "line": first["line"]}, "source": "static"},
                    extra=f"{key}",
                )
            )
        else:
            seen.setdefault(key, r)
        for model_field in ("request_model", "response_model"):
            model = r.get(model_field)
            if (
                model
                and isinstance(model, str)
                and model[:1].isupper()
                and model.split("[")[0] not in classes
                and model.split("[")[0] not in ("Any", "None", "dict", "list", "Dict", "List", "Response")
            ):
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="api.unresolved_schema",
                        category="api",
                        severity="medium",
                        confidence="low",
                        kind="static_indicator",
                        title=f"Schema {model} not found in the source",
                        description=f"{r['method']} {r['path']} references {model_field.replace('_', ' ')} "
                        f"{model}, which is not declared in this repository (it may come from a dependency).",
                        path=r["file"],
                        line_start=r["line"],
                        recommendation="Check the schema reference.",
                        evidence={"model": model, "source": "static"},
                        extra=f"{model_field}|{model}",
                    )
                )

    spec_ops: set[tuple[str, str]] = set()
    for path, doc in specs:
        if (
            not isinstance(doc, dict)
            or not ({"openapi", "swagger"} & set(doc))
            or not isinstance(doc.get("paths"), dict)
        ):
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="api.openapi_structure",
                    category="api",
                    severity="high",
                    confidence="high",
                    kind="policy_violation",
                    title="Not a valid OpenAPI/Swagger document",
                    description="Missing 'openapi'/'swagger' version or 'paths' object.",
                    path=path,
                    recommendation="Fix the document structure.",
                )
            )
            continue
        op_ids: dict[str, str] = {}
        for p, item in doc["paths"].items():
            if not isinstance(item, dict):
                continue
            for method, op in item.items():
                if method not in HTTP or not isinstance(op, dict):
                    continue
                spec_ops.add((method.upper(), normalize_path(p)))
                if "responses" not in op:
                    findings.append(
                        finding(
                            check_id=CHECK,
                            rule="api.openapi_missing_responses",
                            category="api",
                            severity="medium",
                            confidence="high",
                            kind="policy_violation",
                            title=f"{method.upper()} {p} declares no responses",
                            description="Every operation must declare responses.",
                            path=path,
                            recommendation="Declare the operation's responses.",
                            extra=f"{method}|{p}",
                        )
                    )
                oid = op.get("operationId")
                if isinstance(oid, str):
                    if oid in op_ids:
                        findings.append(
                            finding(
                                check_id=CHECK,
                                rule="api.openapi_duplicate_operation_id",
                                category="api",
                                severity="medium",
                                confidence="high",
                                kind="policy_violation",
                                title=f"Duplicate operationId {oid}",
                                description=f"Used by {op_ids[oid]} and {method.upper()} {p}.",
                                path=path,
                                recommendation="Make operationIds unique.",
                                extra=oid,
                            )
                        )
                    op_ids[oid] = f"{method.upper()} {p}"
        for ref in sorted(set(_refs(doc))):
            if not _resolve(doc, ref):
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="api.openapi_unresolved_ref",
                        category="api",
                        severity="high",
                        confidence="high",
                        kind="policy_violation",
                        title=f"Unresolved $ref {ref[:120]}",
                        description="The reference does not resolve inside the document.",
                        path=path,
                        recommendation="Define the referenced component or fix the reference.",
                        extra=ref[:200],
                    )
                )
    code_ops = {(r["method"], r["normalized"]) for r in routes if r["method"] != "ANY" and r["prefix_resolved"]}
    if specs and code_ops:
        for method, p in sorted(code_ops - spec_ops):
            r = seen[(method, p)]
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="api.undocumented_route",
                    category="api",
                    severity="medium",
                    confidence="medium",
                    kind="static_indicator",
                    title=f"{method} {r['path']} is not in the OpenAPI document",
                    description="Declared in code but absent from the specification (static comparison).",
                    path=r["file"],
                    line_start=r["line"],
                    recommendation="Document the route or remove it.",
                    extra=f"{method}|{p}",
                )
            )
        for method, p in sorted(spec_ops - code_ops):
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="api.unimplemented_operation",
                    category="api",
                    severity="medium",
                    confidence="low",
                    kind="static_indicator",
                    title=f"{method} {p} documented but not found in code",
                    description="Present in the specification; no matching route was found by "
                    "static analysis (dynamic registration is not detected).",
                    path=specs[0][0],
                    recommendation="Implement the operation or remove it from the specification.",
                    extra=f"{method}|{p}",
                )
            )
    compatibility: dict[str, Any] = {"baseline_run_id": None}
    if baseline is not None:
        before = {(r["method"], r["normalized"]) for r in baseline.get("routes", [])}
        now = {(r["method"], r["normalized"]) for r in routes}
        removed, added = sorted(before - now), sorted(now - before)
        compatibility = {
            "baseline_run_id": baseline.get("run_id"),
            "removed": [list(x) for x in removed],
            "added": [list(x) for x in added],
        }
        for method, p in removed:
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="api.breaking_route_removed",
                    category="api",
                    severity="high",
                    confidence="medium",
                    kind="policy_violation",
                    title=f"Breaking change: {method} {p} removed",
                    description="The route exists in the baseline run's input and not in this one.",
                    recommendation="Keep the route, version the API, or record an accepted risk.",
                    evidence={"baseline_run_id": baseline.get("run_id"), "source": "static"},
                    extra=f"{method}|{p}",
                )
            )
    applicable = bool(routes or specs or unsupported_specs)
    return {
        "status": "completed" if applicable else "not_applicable",
        "findings": findings,
        "details": {
            "routes": routes[:1000],
            "route_count": len(routes),
            "openapi_documents": [p for p, _ in specs],
            "unsupported_documents": unsupported_specs,
            "compatibility": compatibility,
            "source": "static analysis (no endpoint was called)",
            "note": "YAML OpenAPI documents are listed but not validated (no YAML parser is bundled)."
            if unsupported_specs
            else None,
        },
    }
