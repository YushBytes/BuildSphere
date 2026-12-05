"""
Deterministic fake providers (Phase 9) for development and tests ONLY:
configuration refuses them when ENVIRONMENT=production (DELIVERY_FAKE_PROVIDERS).

They are file-backed under WORKSPACE_ROOT/fake-providers so separate API and
worker processes (docker compose) see the same state. They implement the same
semantics the real providers must honour: fast-forward-only branch updates,
no force pushes, idempotent submissions, explicit rollback support. Nothing
here contacts a network or deploys anything real.
"""

import base64
import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any

from src.config import get_settings

from .providers import (
    BranchInfo,
    CommitInfo,
    DeploymentStatus,
    FileChange,
    HealthResult,
    ProviderError,
    RepositoryInfo,
    TreeEntry,
    git_blob_sha,
)

_LOCK = threading.Lock()


def _root() -> Path:
    root = Path(get_settings().workspace_root) / "fake-providers"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:150]


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(path: Path, doc: dict[str, Any]) -> None:
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


class FakeRepositoryProvider:
    name = "fake"

    def _path(self, owner: str, repo: str) -> Path:
        return _root() / f"repo-{_safe(owner)}__{_safe(repo)}.json"

    def _doc(self, owner: str, repo: str) -> dict[str, Any]:
        doc = _load(self._path(owner, repo))
        if not doc:
            raise ProviderError("REPOSITORY_NOT_FOUND", f"Repository {owner}/{repo} does not exist.")
        fail = doc.get("fail") or {}
        if fail.get("all"):
            raise ProviderError(fail["all"], "The provider reported an error.", retryable=fail["all"] == "TIMEOUT")
        return doc

    def _maybe_fail(self, doc: dict[str, Any], op: str) -> None:
        code = (doc.get("fail") or {}).get(op)
        if code:
            raise ProviderError(code, f"The provider rejected {op}.", retryable=code == "TIMEOUT")

    @staticmethod
    def _commit_sha(tree: dict[str, Any], parents: list[str], message: str) -> str:
        return hashlib.sha1(
            json.dumps([sorted(tree.items()), parents, message]).encode(), usedforsecurity=False
        ).hexdigest()

    # ── test/development helpers ─────────────────────────────────────────────

    def seed(
        self,
        owner: str,
        repo: str,
        files: dict[str, bytes],
        *,
        default_branch: str = "main",
        private: bool = False,
        protected: tuple[str, ...] = ("main",),
        symlinks: dict[str, str] | None = None,
    ) -> str:
        with _LOCK:
            blobs = {git_blob_sha(d): base64.b64encode(d).decode() for d in files.values()}
            tree = {p: ["100644", git_blob_sha(d)] for p, d in files.items()}
            for p, target in (symlinks or {}).items():
                data = target.encode()
                blobs[git_blob_sha(data)] = base64.b64encode(data).decode()
                tree[p] = ["120000", git_blob_sha(data)]
            sha = self._commit_sha(tree, [], "initial commit")
            _save(
                self._path(owner, repo),
                {
                    "full_name": f"{owner}/{repo}",
                    "default_branch": default_branch,
                    "private": private,
                    "protected": list(protected),
                    "branches": {default_branch: sha},
                    "commits": {sha: {"tree": tree, "parents": [], "message": "initial commit"}},
                    "blobs": blobs,
                    "fail": {},
                },
            )
            return sha

    def exists(self, owner: str, repo: str) -> bool:
        return self._path(owner, repo).exists()

    def mutate(self, owner: str, repo: str, fn: Any) -> None:
        with _LOCK:
            doc = _load(self._path(owner, repo))
            fn(doc)
            _save(self._path(owner, repo), doc)

    def user_commit(self, owner: str, repo: str, branch: str, files: dict[str, bytes | None], message: str) -> str:
        """Simulates someone else pushing to `branch` (used to test concurrent target updates)."""
        head = self.branch(owner, repo, branch)
        assert head is not None
        commit = self.create_commit(
            owner, repo, base_commit=head.sha, message=message, changes=[FileChange(p, d) for p, d in files.items()]
        )
        self.update_branch(owner, repo, branch, commit.sha, expected_sha=head.sha)
        return commit.sha

    def read_file(self, owner: str, repo: str, commit_sha: str, path: str) -> bytes | None:
        doc = self._doc(owner, repo)
        entry = doc["commits"][commit_sha]["tree"].get(path)
        return base64.b64decode(doc["blobs"][entry[1]]) if entry else None

    # ── RepositoryProvider ───────────────────────────────────────────────────

    def repository(self, owner: str, repo: str) -> RepositoryInfo:
        doc = self._doc(owner, repo)
        return RepositoryInfo(doc["full_name"], doc["default_branch"], doc["private"], f"fake:{owner}/{repo}")

    def branches(self, owner: str, repo: str) -> list[BranchInfo]:
        doc = self._doc(owner, repo)
        return [BranchInfo(n, s, n in doc["protected"]) for n, s in sorted(doc["branches"].items())]

    def branch(self, owner: str, repo: str, name: str) -> BranchInfo | None:
        doc = self._doc(owner, repo)
        sha = doc["branches"].get(name)
        return BranchInfo(name, sha, name in doc["protected"]) if sha else None

    def commit(self, owner: str, repo: str, sha: str) -> CommitInfo:
        doc = self._doc(owner, repo)
        c = doc["commits"].get(sha)
        if c is None:
            raise ProviderError("COMMIT_NOT_FOUND", "Commit not found.")
        return CommitInfo(sha, f"tree-{sha}", tuple(c["parents"]), c["message"])

    def tree(self, owner: str, repo: str, commit_sha: str) -> dict[str, TreeEntry]:
        doc = self._doc(owner, repo)
        c = doc["commits"].get(commit_sha)
        if c is None:
            raise ProviderError("COMMIT_NOT_FOUND", "Commit not found.")
        return {p: TreeEntry(m, "commit" if m == "160000" else "blob", s) for p, (m, s) in c["tree"].items()}

    def create_commit(
        self, owner: str, repo: str, *, base_commit: str, changes: list[FileChange], message: str
    ) -> CommitInfo:
        with _LOCK:
            doc = self._doc(owner, repo)
            self._maybe_fail(doc, "create_commit")
            base = doc["commits"].get(base_commit)
            if base is None:
                raise ProviderError("COMMIT_NOT_FOUND", "Base commit not found.")
            tree = dict(base["tree"])
            for ch in changes:
                if ch.content is None:
                    tree.pop(ch.path, None)
                else:
                    sha = git_blob_sha(ch.content)
                    doc["blobs"][sha] = base64.b64encode(ch.content).decode()
                    tree[ch.path] = [ch.mode, sha]
            sha = self._commit_sha(tree, [base_commit], message)
            doc["commits"][sha] = {"tree": tree, "parents": [base_commit], "message": message}
            _save(self._path(owner, repo), doc)
            return CommitInfo(sha, f"tree-{sha}", (base_commit,), message)

    def create_branch(self, owner: str, repo: str, name: str, sha: str) -> BranchInfo:
        with _LOCK:
            doc = self._doc(owner, repo)
            self._maybe_fail(doc, "create_branch")
            if name in doc["branches"]:
                raise ProviderError("BRANCH_EXISTS", f"Branch {name} already exists.")
            if sha not in doc["commits"]:
                raise ProviderError("COMMIT_NOT_FOUND", "Commit not found.")
            doc["branches"][name] = sha
            _save(self._path(owner, repo), doc)
            return BranchInfo(name, sha, False)

    def update_branch(self, owner: str, repo: str, name: str, sha: str, *, expected_sha: str) -> BranchInfo:
        with _LOCK:
            doc = self._doc(owner, repo)
            self._maybe_fail(doc, "update_branch")
            current = doc["branches"].get(name)
            if current is None:
                raise ProviderError("BRANCH_NOT_FOUND", f"Branch {name} does not exist.")
            if current != expected_sha:
                raise ProviderError("STALE_BRANCH", "The branch moved since it was inspected.")
            if expected_sha not in doc["commits"].get(sha, {}).get("parents", []):
                raise ProviderError("NOT_FAST_FORWARD", "Only fast-forward updates are allowed (no force push).")
            doc["branches"][name] = sha
            _save(self._path(owner, repo), doc)
            return BranchInfo(name, sha, name in doc["protected"])


class FakeDeploymentProvider:
    """Behaviour from the target's non-secret config: {"fake": {"status": ..., "health": ..., "rollback": bool}}."""

    name = "fake"

    def __init__(self) -> None:
        self.supports_rollback = True

    def _path(self, target: dict[str, Any]) -> Path:
        return _root() / f"deploy-{_safe(target['id'])}.json"

    @staticmethod
    def _behaviour(target: dict[str, Any]) -> dict[str, Any]:
        configured = (target.get("config") or {}).get("fake", {})
        return {"status": "ready", "health": "healthy", "rollback": True, **configured}

    def validate_target(self, target: dict[str, Any]) -> None:
        b = self._behaviour(target)
        if b["status"] not in ("ready", "failed", "pending") or b["health"] not in (
            "healthy",
            "unhealthy",
            "unavailable",
        ):
            raise ProviderError("INVALID_TARGET", "Unknown fake behaviour.")

    def submit(
        self,
        target: dict[str, Any],
        *,
        idempotency_key: str,
        artifact: bytes,
        artifact_sha256: str,
        metadata: dict[str, Any],
        secrets: dict[str, str],
    ) -> str:
        if hashlib.sha256(artifact).hexdigest() != artifact_sha256:
            raise ProviderError("ARTIFACT_MISMATCH", "The artifact does not match its declared hash.")
        b = self._behaviour(target)
        with _LOCK:
            doc = _load(self._path(target))
            deployments = doc.setdefault("deployments", {})
            for did, d in deployments.items():
                if d["idempotency_key"] == idempotency_key:
                    return str(did)  # idempotent: the same request never deploys twice
            did = f"fd-{hashlib.sha256(idempotency_key.encode()).hexdigest()[:12]}"
            deployments[did] = {
                "idempotency_key": idempotency_key,
                "artifact_sha256": artifact_sha256,
                "metadata": metadata,
                "secret_names": sorted(secrets),
                "state": b["status"],
                "url": f"https://{_safe(target['name'])}.fake-deploy.invalid/{did}",
                "kind": "deploy",
            }
            doc["active"] = did if b["status"] == "ready" else doc.get("active")
            _save(self._path(target), doc)
            return did

    def status(self, target: dict[str, Any], deployment_id: str) -> DeploymentStatus:
        d = _load(self._path(target)).get("deployments", {}).get(deployment_id)
        if d is None:
            raise ProviderError("DEPLOYMENT_NOT_FOUND", "Deployment not found.")
        return DeploymentStatus(d["state"], d["url"], d["artifact_sha256"], {"kind": d["kind"]})

    def health(self, target: dict[str, Any], deployment_id: str) -> HealthResult:
        b = self._behaviour(target)
        doc = _load(self._path(target))
        if deployment_id not in doc.get("deployments", {}):
            raise ProviderError("DEPLOYMENT_NOT_FOUND", "Deployment not found.")
        if b["health"] == "unavailable":
            return HealthResult(False, False, {"reason": "the provider offers no health signal for this target"})
        active = doc.get("active") == deployment_id
        healthy = b["health"] == "healthy" or doc["deployments"][deployment_id]["kind"] == "rollback"
        return HealthResult(True, healthy and active, {"active": active, "provider_health": b["health"]})

    def rollback(self, target: dict[str, Any], *, idempotency_key: str, to_deployment_id: str) -> str:
        if not self._behaviour(target)["rollback"]:
            raise ProviderError("ROLLBACK_NOT_SUPPORTED", "This target does not support rollback.")
        with _LOCK:
            doc = _load(self._path(target))
            deployments = doc.setdefault("deployments", {})
            previous = deployments.get(to_deployment_id)
            if previous is None or previous["state"] != "ready":
                raise ProviderError("ROLLBACK_TARGET_INVALID", "The rollback target is not a ready deployment.")
            for did, d in deployments.items():
                if d["idempotency_key"] == idempotency_key:
                    return str(did)
            did = f"fr-{hashlib.sha256(idempotency_key.encode()).hexdigest()[:12]}"
            deployments[did] = {
                **previous,
                "idempotency_key": idempotency_key,
                "kind": "rollback",
                "state": "ready",
                "rollback_to": to_deployment_id,
            }
            doc["active"] = did
            _save(self._path(target), doc)
            return did


def deployment_provider(name: str) -> FakeDeploymentProvider:
    if name == "fake" and get_settings().delivery_fake_providers:
        return FakeDeploymentProvider()
    raise ProviderError(
        "PROVIDER_UNAVAILABLE",
        f"Deployment provider {name!r} is not available (no live deployment "
        "provider is integrated; fake providers are disabled).",
    )
