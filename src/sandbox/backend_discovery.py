"""Bounded declarative OpenAPI parsing and reuse of existing static route extraction."""

import math
import re

import yaml
from sqlalchemy import select

from src.project_intel.analyzers import analyze_file
from src.project_intel.models import SnapshotFile
from src.project_intel.preview import scoped_snapshot
from src.project_intel.source import SourceUnavailable, verified_content

from .backend_validation import bounded_schema


def bounded_data(value: object, depth: int = 0, budget: list[int] | None = None, seen: set[int] | None = None) -> None:
    budget = budget if budget is not None else [4000]
    seen = seen if seen is not None else set()
    budget[0] -= 1
    if budget[0] < 0 or depth > 16:
        raise ValueError("The document exceeds the structural budget")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite JSON numbers are unsupported")
    if isinstance(value, (dict, list)):
        if id(value) in seen:
            raise ValueError("Recursive or aliased documents are unsupported")
        seen.add(id(value))
        for item in value.values() if isinstance(value, dict) else value:
            bounded_data(item, depth + 1, budget, seen)


def openapi(text: str) -> dict:
    if len(text.encode()) > 65536:
        raise ValueError("OpenAPI document exceeds 64 KiB")
    doc = yaml.safe_load(text)
    bounded_data(doc)
    if (
        not isinstance(doc, dict)
        or not str(doc.get("openapi", "")).startswith(("3.0.", "3.1."))
        or not isinstance(doc.get("paths"), dict)
    ):
        raise ValueError("Supported specifications are OpenAPI 3.0/3.1 JSON or safe YAML")
    remaining = [4000]

    def resolve(value, trail=(), depth=0):
        remaining[0] -= 1
        if remaining[0] < 0 or depth > 16:
            raise ValueError("Expanded specification exceeds the structural budget")
        if isinstance(value, dict):
            if "$ref" in value:
                if set(value) != {"$ref"}:
                    raise ValueError("Reference siblings are unsupported; inline the complete schema")
                ref = value["$ref"]
                if not isinstance(ref, str) or not ref.startswith("#/") or ref in trail or len(trail) > 8:
                    raise ValueError("Remote or cyclic specification references are unsupported")
                target = doc
                for key in ref[2:].split("/"):
                    target = target[key.replace("~1", "/").replace("~0", "~")]
                return resolve(target, (*trail, ref), depth + 1)
            return {key: resolve(item, trail, depth + 1) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item, trail, depth + 1) for item in value]
        return value

    endpoints = []
    for path, methods in doc["paths"].items():
        if not isinstance(path, str) or not path.startswith("/") or len(path) > 256:
            raise ValueError("The specification contains an unsupported operation path")
        if not isinstance(methods, dict):
            continue
        for method, raw in methods.items():
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
                continue
            operation = resolve(raw)
            schemas = {}
            unsupported = []
            request_schema = None
            try:
                raw_schema = (
                    operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
                )
                if raw_schema is not None:
                    request_schema = bounded_schema(raw_schema)
            except Exception:
                unsupported.append("The declared request schema is outside the safe supported subset")
            for status, response in operation.get("responses", {}).items():
                try:
                    schema = response.get("content", {}).get("application/json", {}).get("schema")
                    if schema is not None:
                        schemas[str(status)] = bounded_schema(schema)
                except (ValueError, TypeError) as error:
                    unsupported.append(str(error)[:100])
            endpoints.append(
                {
                    "method": method.upper(),
                    "path": str(path)[:256],
                    "summary": str(operation.get("summary", ""))[:160],
                    "schemas": schemas,
                    "request_schema": request_schema,
                    "security": operation.get("security", doc.get("security", [])),
                    "provenance": "authorized_openapi",
                    "unsupported": unsupported,
                    "source": None,
                }
            )
            if len(endpoints) > 64:
                raise ValueError("The specification exceeds the 64-operation budget")
    return {
        "endpoints": endpoints,
        "spec_version": doc["openapi"],
        "servers_ignored": True,
        "internal_traces": "unavailable",
        "database": "not directly observed",
    }


def from_source(db, project, version: str) -> dict:
    scoped_snapshot(db, project, version)
    rows = list(
        db.scalars(
            select(SnapshotFile)
            .where(SnapshotFile.snapshot_id == version, SnapshotFile.content_status == "stored")
            .limit(401)
        )
    )
    endpoints = []
    scanned = 0
    for row in rows:
        if row.language not in {"python", "javascript", "typescript"} or row.size_bytes > 128000:
            continue
        scanned += row.size_bytes
        if scanned > 1000000:
            break
        try:
            parsed = analyze_file(row.path, row.language, verified_content(project, row))
        except SourceUnavailable:
            continue
        for route in parsed["routes"]:
            canonical = re.sub(r"<(?:[A-Za-z_]+:)?([A-Za-z_][A-Za-z0-9_]*)>", r"{\1}", route["path"])
            canonical = re.sub(r":([A-Za-z_][A-Za-z0-9_]*)", r"{\1}", canonical)
            endpoints.append(
                {
                    "method": route["method"],
                    "path": canonical,
                    "source_declaration": route["path"],
                    "summary": route.get("handler", ""),
                    "schemas": {},
                    "security": route["auth"],
                    "provenance": "static_source",
                    "source": {"path": row.path, "line": route["line_start"], "sha256": row.sha256},
                    "unsupported": [],
                }
            )
            if len(endpoints) >= 64:
                break
        if len(endpoints) >= 64:
            break
    return {
        "endpoints": endpoints,
        "scanned_bytes": scanned,
        "source_complete": len(rows) <= 400 and scanned <= 1000000 and len(endpoints) < 64,
        "internal_traces": "unavailable",
        "database": "source relationships are not runtime database proof",
    }
