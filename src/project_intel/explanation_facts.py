"""Literal facts derived from the exact excerpt being cited, without executing it."""

import ast
import json
import re
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel

from .analyzers import HTTP_METHODS
from .dependencies import analyze_manifest
from .foundation import SourceEvidence

FactKind = Literal["route", "project", "dependency", "function", "class", "call", "setting"]


class SourceFact(BaseModel):
    kind: FactKind
    subject: str
    value: str


def _python_facts(text: str, declared_route: str | None) -> list[SourceFact]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    facts: list[SourceFact] = []
    framework_imports = {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module in {"fastapi", "flask"}
        for alias in node.names
        if alias.name in {"FastAPI", "APIRouter", "Flask", "Blueprint"}
    }
    routers = {
        node.targets[0].id
        for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id in framework_imports
    }
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            facts.append(SourceFact(kind="class", subject=node.name, value=node.name))
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        facts.append(SourceFact(kind="function", subject=node.name, value=node.name))
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and dec.func.attr in HTTP_METHODS
                and dec.args
                and isinstance(dec.args[0], ast.Constant)
                and isinstance(dec.args[0].value, str)
                and dec.args[0].value.startswith("/")
            ):
                route = f"{dec.func.attr.upper()} {dec.args[0].value}"
                if route == declared_route or isinstance(dec.func.value, ast.Name) and dec.func.value.id in routers:
                    facts.append(SourceFact(kind="route", subject=node.name, value=route))
        body = list(ast.walk(ast.Module(body=node.body, type_ignores=[])))
        if any(isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)) for item in body):
            continue
        for call in body:
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
                facts.append(SourceFact(kind="call", subject=node.name, value=call.func.id))
    return facts


def source_facts(evidence: SourceEvidence) -> list[SourceFact]:
    if len(evidence.lines) > 120 or sum(len(line) for line in evidence.lines) > 4800:
        return []
    text = "\n".join(evidence.lines)
    path = PurePosixPath(evidence.path)
    if path.suffix == ".py":
        facts = _python_facts(text, evidence.declared_route)
    else:
        facts = _data_facts(path, text, evidence.start_line)
    return facts


def _data_facts(path: PurePosixPath, text: str, start: int) -> list[SourceFact]:
    if start != 1:
        return []
    manifest = analyze_manifest(str(path), text) if path.name in {"package.json", "pyproject.toml"} else None
    if manifest is not None:
        facts: list[SourceFact] = []
        package = manifest.get("package")
        if isinstance(package, str) and package:
            facts.append(SourceFact(kind="project", subject="package name", value=package))
        for dep in manifest.get("dependencies", []):
            if dep["scope"] == "runtime" and re.fullmatch(r"[@\w./-]+", dep["name"]):
                spec = dep["spec"] or ""
                if re.fullmatch(r"[\w.!=~^<>=*+, -]*", spec):
                    facts.append(SourceFact(kind="dependency", subject=dep["name"], value=spec))
        return facts
    if path.suffix != ".json":
        return []
    try:
        data = json.loads(text, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        return []
    if not isinstance(data, dict):
        return []
    return [
        SourceFact(kind="setting", subject=key, value=json.dumps(value, ensure_ascii=False))
        for key, value in data.items()
        if type(value) in (bool, int, float) or value is None
    ]


def _unique_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON settings.")
    return result


def direct_answer(question: str, facts: list[SourceFact]) -> str | None:
    """Return a fact, an empty string for unresolved lookups, or None for interpretation."""
    q = " ".join(question.casefold().strip(" ?").split())
    route = re.fullmatch(r"(?:what|which) (?:http )?(?:route|endpoint) does ([\w.]+) declare", q)
    call = re.fullmatch(r"(?:what|which) (?:helper|function) does ([\w.]+) call", q)
    if route or call:
        kind = "route" if route else "call"
        match = route or call
        assert match is not None
        values = [f for f in facts if f.kind == kind and f.subject.casefold() == match[1]]
        if len(values) == 1:
            fact = values[0]
            return f"{fact.subject} declares {fact.value}." if route else f"{fact.subject} calls {fact.value}()."
        return ""
    if re.fullmatch(r"what is the (?:declared )?(?:project|package) name", q):
        projects = [fact.value for fact in facts if fact.kind == "project"]
        if len(projects) == 1:
            return f"The declared project name is {projects[0]}."
        return ""
    if re.fullmatch(r"(?:which|what) direct (?:package|dependency)(?: and version)? is declared", q):
        deps = [fact for fact in facts if fact.kind == "dependency"]
        if len(deps) == 1:
            return f"The direct dependency is {deps[0].subject}{deps[0].value}."
        return ""
    setting = re.fullmatch(r"what ([\w -]+) is configured|is the ([\w -]+?)(?: flag)? true or false in this file", q)
    if setting:
        key = setting[1] or setting[2]
        values = [
            fact
            for fact in facts
            if fact.kind == "setting"
            and fact.subject.casefold().replace("_", " ").replace("-", " ") in {key, f"{key} seconds"}
        ]
        if len(values) == 1:
            fact = values[0]
            units = " seconds" if fact.subject.endswith("_seconds") else ""
            return f"{fact.subject} is {fact.value}{units}."
        return ""
    return None
