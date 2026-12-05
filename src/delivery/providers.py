"""
Provider-neutral interfaces (Phase 9): repository providers, deployment
providers and the credential/secret boundary. The domain layer and workflows
only use these; provider specifics live in `github.py` and `fakes.py`.

Repository providers never force-push or rewrite history: `update_branch` is
fast-forward only and must be given the expected current head.
"""

import hashlib
from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message[:500], retryable


@dataclass(frozen=True)
class RepositoryInfo:
    full_name: str
    default_branch: str
    private: bool
    provider_id: str | None = None


@dataclass(frozen=True)
class BranchInfo:
    name: str
    sha: str
    protected: bool = False


@dataclass(frozen=True)
class TreeEntry:
    mode: str  # 100644 | 100755 | 120000 (symlink) | 160000 (submodule)
    type: str  # blob | commit
    sha: str  # git object id


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    tree_sha: str
    parents: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class FileChange:
    path: str
    content: bytes | None  # None: delete
    mode: str = "100644"


def git_blob_sha(data: bytes) -> str:
    """The git object id of a blob (sha1 of 'blob <len>\\0<data>'), used to compare content with remote trees."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()


class RepositoryProvider(Protocol):
    name: str

    def repository(self, owner: str, repo: str) -> RepositoryInfo: ...

    def branches(self, owner: str, repo: str) -> list[BranchInfo]: ...

    def branch(self, owner: str, repo: str, name: str) -> BranchInfo | None: ...

    def commit(self, owner: str, repo: str, sha: str) -> CommitInfo: ...

    def tree(self, owner: str, repo: str, commit_sha: str) -> dict[str, TreeEntry]: ...

    def create_commit(
        self, owner: str, repo: str, *, base_commit: str, changes: list[FileChange], message: str
    ) -> CommitInfo: ...

    def create_branch(self, owner: str, repo: str, name: str, sha: str) -> BranchInfo: ...

    def update_branch(self, owner: str, repo: str, name: str, sha: str, *, expected_sha: str) -> BranchInfo: ...


@dataclass
class DeploymentStatus:
    state: str  # pending | running | ready | failed | cancelled
    url: str | None = None
    artifact_sha256: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class HealthResult:
    available: bool
    healthy: bool = False
    detail: dict[str, Any] = field(default_factory=dict)


class DeploymentProvider(Protocol):
    name: str
    supports_rollback: bool

    def validate_target(self, target: dict[str, Any]) -> None: ...

    def submit(
        self,
        target: dict[str, Any],
        *,
        idempotency_key: str,
        artifact: bytes,
        artifact_sha256: str,
        metadata: dict[str, Any],
        secrets: dict[str, str],
    ) -> str: ...

    def status(self, target: dict[str, Any], deployment_id: str) -> DeploymentStatus: ...

    def health(self, target: dict[str, Any], deployment_id: str) -> HealthResult: ...

    def rollback(self, target: dict[str, Any], *, idempotency_key: str, to_deployment_id: str) -> str: ...


class SecretProvider(Protocol):
    """Resolves a *reference* to a value at the moment of use. Values are never stored, logged or returned."""

    name: str

    def resolve(self, locator: str) -> str: ...
