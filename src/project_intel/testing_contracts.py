"""Bounded user-approved browser tasks. Application text never defines authority."""

from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["preview", "website"]
    preview_run_id: UUID | None = None
    version_id: UUID | None = None
    url: str = Field(default="", max_length=512)
    authorized: Literal[True]
    allow_disposable_mutations: bool = False
    viewport: Literal["desktop", "mobile"] = "desktop"
    allowed_paths: list[str] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.kind == "preview" and (not self.preview_run_id or not self.version_id):
            raise ValueError("Private testing requires an exact preview and immutable version")
        if self.kind == "website":
            if self.preview_run_id is not None:
                raise ValueError("A live website cannot borrow a private preview identity")
            parsed = urlsplit(self.url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.port not in {None, 443}
                or parsed.fragment
                or self.allow_disposable_mutations
            ):
                raise ValueError("Website testing requires an authorized HTTPS target and read-only actions")
            if not self.allowed_paths or any(
                not path.startswith("/") or path.startswith("//") or len(path) > 256 for path in self.allowed_paths
            ):
                raise ValueError("Approve exact read-only website paths, including required asset paths")
            resource = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
            if resource not in self.allowed_paths:
                raise ValueError("The initial page must be in the approved path set")
        return self


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=100)
    action: Literal["click", "fill", "press", "assert"]
    role: Literal["button", "link", "textbox", "checkbox", "heading"] = "button"
    name: str = Field(default="", max_length=120)
    value: str = Field(default="", max_length=200)
    assertion: Literal["text_visible", "path_equals", "control_visible"]
    expected: str = Field(min_length=1, max_length=160)


class TestPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona: str = Field(min_length=8, max_length=240)
    task: str = Field(min_length=8, max_length=320)
    steps: list[Step] = Field(min_length=1, max_length=8)


class Recommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation: str = Field(min_length=8, max_length=240)
    recommendation: str = Field(min_length=8, max_length=240)
    evidence_ids: list[str] = Field(min_length=1, max_length=8)


class Interpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Recommendation] = Field(max_length=5)
