"""Reviewed backend requests and bounded JSON assertions, never executable AI code."""

import json
import re
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["preview", "external"]
    authorized: Literal[True]
    version_id: UUID | None = None
    preview_run_id: UUID | None = None
    url: str = Field(default="", max_length=512)
    allowed_paths: list[str] = Field(min_length=1, max_length=32)
    allowed_methods: list[Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]] = Field(
        min_length=1, max_length=7
    )
    disposable_mutations: bool = False
    external_side_effects: bool = False
    load_approved: bool = False
    credentials: dict[str, str] = Field(default_factory=dict, max_length=2)

    @model_validator(mode="after")
    def scope(self):
        if self.kind == "preview" and (not self.version_id or not self.preview_run_id):
            raise ValueError("An exact private preview and immutable version are required")
        if self.kind == "external":
            parsed = urlsplit(self.url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.port not in {None, 443}
                or parsed.query
                or parsed.fragment
                or parsed.path not in {"", "/"}
                or self.preview_run_id
            ):
                raise ValueError("Use one explicit HTTPS origin without credentials or query parameters")
        for path in self.allowed_paths:
            if (
                not re.fullmatch(r"/[A-Za-z0-9_./~?=&%+,{}-]{0,255}", path)
                or path.startswith("//")
                or ".." in path
                or "%" in path
            ):
                raise ValueError("Approve bounded origin-relative paths; encoded paths and traversal are unsupported")
        for alias, reference in self.credentials.items():
            if alias not in {"primary", "other"} or not re.fullmatch(r"secret:[0-9a-f-]{36}", reference):
                raise ValueError("Credentials must be named primary/other managed secret references")
        if len(set(self.credentials.values())) != len(self.credentials):
            raise ValueError("Primary and other-owner profiles must use distinct secret references")
        return self


class Assertion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal[
        "json_equals", "json_present", "json_absent", "header_equals", "body_contains", "schema", "latency_ms"
    ]
    pointer: str = Field(default="", max_length=160)
    expected: object = None
    schema_value: dict = Field(default_factory=dict)


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=100)
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    path: str = Field(min_length=1, max_length=256)
    identity: Literal["none", "primary", "other", "invalid"]
    body: object = None
    expected_status: int = Field(ge=100, le=599)
    assertions: list[Assertion] = Field(min_length=1, max_length=8)
    category: Literal[
        "contract", "authentication", "ownership", "invalid_input", "edge_case", "persistence", "security", "workflow"
    ] = "contract"


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=8, max_length=160)
    steps: list[Step] = Field(min_length=1, max_length=10)


def resource_allowed(path: str, grants: list[str]) -> bool:
    if not re.fullmatch(r"/[A-Za-z0-9_./~?=&+,-]{0,511}", path) or path.startswith("//") or ".." in path:
        return False
    for grant in grants:
        pattern = re.escape(grant)
        pattern = re.sub(r"\\\{[A-Za-z_][A-Za-z0-9_]*\\\}", r"[A-Za-z0-9_-]{1,80}", pattern)
        if re.fullmatch(pattern, path):
            return True
    return False


def validate_plan(plan: Plan, target: Target) -> None:
    if len(json.dumps(plan.model_dump()).encode()) > 24000:
        raise ValueError("The reviewed plan exceeds the request budget")
    for step in plan.steps:
        check_path = re.sub(r"\{\{[0-9]+\.[A-Za-z0-9_.-]+\}\}", "reviewed", step.path)
        if not resource_allowed(check_path, target.allowed_paths) or step.method not in target.allowed_methods:
            raise ValueError("A step exceeds the reviewed method/path grant")
        if step.identity in {"primary", "other"} and step.identity not in target.credentials:
            raise ValueError("This plan needs an explicitly selected managed credential")
        if step.method not in {"GET", "HEAD", "OPTIONS"}:
            if target.kind == "preview" and not target.disposable_mutations:
                raise ValueError("Approve disposable private-preview mutations first")
            if target.kind == "external" and not target.external_side_effects:
                raise ValueError("External side effects require explicit approval")
