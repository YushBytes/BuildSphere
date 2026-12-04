"""
Architecture policy verification (Phase 7), over the Phase 5 import graph
(resolved internal imports and external imports, from source).

A policy is a versioned JSON document (`buildsphere.architecture-policy/1`).
Rules with level "error" produce policy violations (they can block a gate);
level "warning" produces recommendations (never blocking). Policies come from
the project's stored policy (admin-managed, versioned), else from
`.buildsphere/architecture-policy.json` in the source, else the default
policy (cycles reported as recommendations only). Architecture is never
modified.
"""

import fnmatch
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.project_intel import architecture

from .contracts import finding

CHECK = "architecture"
POLICY_SCHEMA = "buildsphere.architecture-policy/1"
REPO_POLICY_PATH = ".buildsphere/architecture-policy.json"


class Layer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    paths: list[str] = Field(min_length=1, max_length=50)


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    type: Literal["forbidden_import", "no_cycles", "forbidden_call", "allowed_external", "layers"]
    level: Literal["error", "warning"] = "error"
    severity: Literal["critical", "high", "medium", "low"] = "high"
    description: str = Field(default="", max_length=500)
    source: list[str] = Field(default_factory=list, max_length=50)  # path globs the rule applies to
    target: list[str] = Field(default_factory=list, max_length=50)  # path globs (internal) for forbidden_import
    modules: list[str] = Field(default_factory=list, max_length=200)  # module patterns (external imports / calls)
    except_paths: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _shape(self) -> "Rule":
        if self.type == "forbidden_import" and not (self.target or self.modules):
            raise ValueError(f"rule {self.id}: forbidden_import needs target globs or modules")
        if self.type in ("forbidden_call", "allowed_external") and not self.modules:
            raise ValueError(f"rule {self.id}: {self.type} needs modules")
        return self


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_: Literal["buildsphere.architecture-policy/1"] = Field(alias="schema")
    version: str = Field(min_length=1, max_length=40)
    layers: list[Layer] = Field(default_factory=list, max_length=20)  # ordered top (callers) -> bottom
    rules: list[Rule] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _unique(self) -> "Policy":
        ids = [r.id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("rule ids must be unique")
        return self


DEFAULT_POLICY: dict[str, Any] = {
    "schema": POLICY_SCHEMA,
    "version": "default-1",
    "rules": [
        {
            "id": "no-cycles",
            "type": "no_cycles",
            "level": "warning",
            "severity": "medium",
            "description": "Import cycles make modules hard to change independently.",
        }
    ],
}


class PolicyInvalid(ValueError):
    pass


def parse(doc: Any) -> Policy:
    try:
        return Policy.model_validate(doc)
    except ValidationError as exc:
        raise PolicyInvalid(
            "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:10])
        ) from None


def _glob(pattern: str) -> re.Pattern[str]:
    parts, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            parts.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            parts.append(".*")
            i += 2
        else:
            parts.append(
                re.escape(pattern[i]) if pattern[i] not in "*?" else ("[^/]*" if pattern[i] == "*" else "[^/]")
            )
            i += 1
    return re.compile("^" + "".join(parts) + "$")


def _matches(path: str, globs: list[str]) -> bool:
    return any(_glob(g).match(path) for g in globs)


def _module_match(module: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(module, p) or module == p or module.startswith(p + ".") for p in patterns)


def select_policy(stored: dict[str, Any] | None, texts: dict[str, str]) -> tuple[dict[str, Any], str]:
    if stored is not None:
        return stored, "project policy (stored)"
    if REPO_POLICY_PATH in texts:
        try:
            return json.loads(texts[REPO_POLICY_PATH]), f"repository file {REPO_POLICY_PATH}"
        except ValueError:
            raise PolicyInvalid(f"{REPO_POLICY_PATH} is not valid JSON") from None
    return DEFAULT_POLICY, "default policy (no project policy configured)"


def evaluate(policy: Policy, static: list[dict[str, Any]]) -> list[dict[str, Any]]:
    edges = architecture.resolve_internal_imports(static)
    internal_modules = {f.get("module", "").split(".")[0] for f in static if f.get("module")}
    findings: list[dict[str, Any]] = []

    def add(
        rule: Rule,
        title: str,
        description: str,
        path: str | None,
        line: int | None,
        extra: str,
        evidence: dict[str, Any],
    ) -> None:
        findings.append(
            finding(
                check_id=CHECK,
                rule=f"architecture.{rule.type}",
                category="architecture",
                severity=rule.severity if rule.level == "error" else "low",
                confidence="high",
                kind="policy_violation" if rule.level == "error" else "recommendation",
                title=title,
                description=description,
                path=path,
                line_start=line,
                recommendation=rule.description or "Restore the intended dependency direction.",
                evidence={"policy_rule": rule.id, "policy_version": policy.version, **evidence},
                extra=f"{rule.id}|{extra}",
            )
        )

    layer_of = {}
    for f in static:
        for idx, layer in enumerate(policy.layers):
            if _matches(f["path"], layer.paths):
                layer_of[f["path"]] = (idx, layer.name)
                break
    for rule in policy.rules:
        if rule.type == "layers":
            for e in edges:
                src, dst = layer_of.get(e["source"]), layer_of.get(e["target"])
                if src and dst and dst[0] < src[0] and not _matches(e["source"], rule.except_paths):
                    add(
                        rule,
                        f"Layer violation: {src[1]} imports {dst[1]}",
                        f"{e['source']} (layer {src[1]}) imports {e['target']} (layer {dst[1]}, above it).",
                        e["source"],
                        e["line"],
                        f"{e['source']}->{e['target']}",
                        {"from": e["source"], "to": e["target"]},
                    )
        elif rule.type == "forbidden_import":
            for e in edges:
                if (
                    rule.target
                    and (not rule.source or _matches(e["source"], rule.source))
                    and _matches(e["target"], rule.target)
                    and not _matches(e["source"], rule.except_paths)
                ):
                    add(
                        rule,
                        f"Forbidden import: {e['source']} -> {e['target']}",
                        f"Rule {rule.id} forbids imports from {rule.source or ['*']} to {rule.target}.",
                        e["source"],
                        e["line"],
                        f"{e['source']}->{e['target']}",
                        {"from": e["source"], "to": e["target"]},
                    )
            if rule.modules:
                for f in static:
                    if rule.source and not _matches(f["path"], rule.source) or _matches(f["path"], rule.except_paths):
                        continue
                    for imp in f.get("imports", []):
                        if not imp.get("relative") and _module_match(imp["module"], rule.modules):
                            add(
                                rule,
                                f"Forbidden import of {imp['module']}",
                                f"{f['path']} imports {imp['module']}, forbidden by rule {rule.id}.",
                                f["path"],
                                imp["line"],
                                f"{f['path']}|{imp['module']}",
                                {"module": imp["module"]},
                            )
        elif rule.type == "no_cycles":
            files = sorted({f["path"] for f in static})
            for cycle in architecture.strongly_connected(files, [(e["source"], e["target"]) for e in edges]):
                if rule.source and not any(_matches(p, rule.source) for p in cycle):
                    continue
                add(
                    rule,
                    f"Import cycle across {len(cycle)} modules",
                    " -> ".join(cycle[:10]),
                    cycle[0],
                    None,
                    "|".join(sorted(cycle)),
                    {"cycle": cycle[:20]},
                )
        elif rule.type == "forbidden_call":
            for f in static:
                if rule.source and not _matches(f["path"], rule.source) or _matches(f["path"], rule.except_paths):
                    continue
                for c in f.get("calls", []):
                    if _module_match(c.get("callee", ""), rule.modules):
                        add(
                            rule,
                            f"Prohibited call {c['callee']}",
                            f"{f['path']} calls {c['callee']}, prohibited by rule {rule.id}.",
                            f["path"],
                            c.get("line"),
                            f"{f['path']}|{c['callee']}|{c.get('line')}",
                            {"callee": c["callee"]},
                        )
        elif rule.type == "allowed_external":
            for f in static:
                if rule.source and not _matches(f["path"], rule.source):
                    continue
                for imp in f.get("imports", []):
                    top = imp["module"].split(".")[0]
                    if imp.get("relative") or not top or top in internal_modules or f["language"] != "python":
                        continue
                    if not _module_match(imp["module"], rule.modules) and not _is_stdlib(top):
                        add(
                            rule,
                            f"External dependency {top} not on the allowlist",
                            f"{f['path']} imports {top}.",
                            f["path"],
                            imp["line"],
                            f"{f['path']}|{top}",
                            {"module": top},
                        )
    unique = {x["fingerprint"]: x for x in findings}
    return list(unique.values())


def _is_stdlib(name: str) -> bool:
    import sys

    return name in sys.stdlib_module_names or name == "__future__"


def scan(view: Any, static: list[dict[str, Any]], stored_policy: dict[str, Any] | None) -> dict[str, Any]:
    if not static:
        return {"status": "not_applicable", "findings": [], "details": {"reason": "no analyzable source"}}
    try:
        doc, source = select_policy(stored_policy, view.texts)
        policy = parse(doc)
    except PolicyInvalid as exc:
        return {
            "status": "error",
            "reason_code": "POLICY_INVALID",
            "findings": [],
            "details": {"error": str(exc)[:1000]},
        }
    findings = evaluate(policy, static)
    return {
        "status": "completed",
        "findings": findings,
        "details": {
            "policy_source": source,
            "policy_version": policy.version,
            "rules": [r.model_dump() for r in policy.rules],
            "layers": [lyr.model_dump() for lyr in policy.layers],
            "modules_analyzed": len(static),
            "violations": sum(1 for f in findings if f["kind"] == "policy_violation"),
            "recommendations": sum(1 for f in findings if f["kind"] == "recommendation"),
        },
    }
