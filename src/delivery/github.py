"""
GitHub repository provider (Phase 9) over the REST git data API.

- Reads: repository metadata, branches, commits, recursive trees (a truncated tree
  fails closed: the conflict check needs the whole tree).
- Writes: blobs -> tree (on the target head's tree, so unrelated files are kept)
  -> commit (parent = target head) -> ref. Ref updates use `force: false` and are
  preceded by a head check: no force push, no history rewrite, no silent overwrite.
- Credentials come only from the credential boundary (`credentials.py`); the token
  is sent in the Authorization header and never logged or included in errors.
  Without a credential only public metadata can be read; writes fail closed.
- Redirects are never followed; responses are size-bounded; only /repos/{owner}/{repo}
  endpoints of the configured repository can be called.

Tested with a recording transport (no live GitHub calls in CI). Live use needs an
operator-provided credential reference; production has none (ADR-018).
"""

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from .providers import BranchInfo, CommitInfo, FileChange, ProviderError, RepositoryInfo, TreeEntry

API = "https://api.github.com"
MAX_RESPONSE = 16 * 1024 * 1024
Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]]
_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        return None


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
) -> tuple[int, dict[str, str], bytes]:
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, exc.read(65536)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError("PROVIDER_UNREACHABLE", "GitHub could not be reached.", retryable=True) from None


class GitHubProvider:
    name = "github"

    def __init__(
        self,
        *,
        token: str | None,
        transport: Transport = urllib_transport,
        timeout: float = 20.0,
        max_requests: int = 2000,
    ):
        self._token = token
        self.transport, self.timeout, self.max_requests, self.requests = transport, timeout, max_requests, 0

    def _call(self, method: str, owner: str, repo: str, path: str, body: dict[str, Any] | None = None) -> Any:
        if not _NAME.match(owner) or not _NAME.match(repo):
            raise ProviderError("INVALID_REPOSITORY", "Invalid repository name.")
        if method != "GET" and not self._token:
            raise ProviderError("CREDENTIAL_REQUIRED", "Repository writes need an authorized credential reference.")
        if self.requests >= self.max_requests:
            raise ProviderError("REQUEST_BUDGET_EXHAUSTED", "The GitHub request budget is used up.")
        self.requests += 1
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "BuildSphere-Delivery",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        data = json.dumps(body).encode() if body is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        status, resp_headers, raw = self.transport(
            method, f"{API}/repos/{owner}/{repo}{path}", headers, data, self.timeout
        )
        if len(raw) > MAX_RESPONSE:
            raise ProviderError("RESPONSE_TOO_LARGE", "The GitHub response exceeds the size limit.")
        if 300 <= status < 400:
            raise ProviderError("REDIRECT_REFUSED", "GitHub responded with a redirect; redirects are not followed.")
        if status in (401, 403):
            limited = resp_headers.get("x-ratelimit-remaining") == "0"
            raise ProviderError(
                "RATE_LIMITED" if limited else "NOT_AUTHORIZED",
                "GitHub rate limit reached."
                if limited
                else "GitHub refused the operation (credential missing or insufficient).",
                retryable=limited,
            )
        if status == 404:
            raise ProviderError(
                "NOT_FOUND", "Repository, branch or object not found (or not visible to this credential)."
            )
        if status in (409, 422):
            raise ProviderError("REJECTED", f"GitHub rejected the operation ({status}).")
        if status == 429:
            raise ProviderError("RATE_LIMITED", "GitHub rate limit reached.", retryable=True)
        if status >= 500:
            raise ProviderError("PROVIDER_ERROR", f"GitHub returned {status}.", retryable=True)
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise ProviderError("INVALID_RESPONSE", "GitHub returned a non-JSON response.") from None

    @staticmethod
    def _field(doc: Any, *keys: str) -> Any:
        for k in keys:
            if not isinstance(doc, dict) or k not in doc:
                raise ProviderError("INVALID_RESPONSE", f"GitHub response is missing {'.'.join(keys)}.")
            doc = doc[k]
        return doc

    def repository(self, owner: str, repo: str) -> RepositoryInfo:
        d = self._call("GET", owner, repo, "")
        full = str(self._field(d, "full_name"))
        if full.lower() != f"{owner}/{repo}".lower():
            raise ProviderError("IDENTITY_MISMATCH", "The repository identity differs from the requested one.")
        return RepositoryInfo(full, str(self._field(d, "default_branch")), bool(d.get("private")), str(d.get("id")))

    def branches(self, owner: str, repo: str) -> list[BranchInfo]:
        out = []
        for b in self._call("GET", owner, repo, "/branches?per_page=100") or []:
            out.append(
                BranchInfo(str(self._field(b, "name")), str(self._field(b, "commit", "sha")), bool(b.get("protected")))
            )
        return out

    def branch(self, owner: str, repo: str, name: str) -> BranchInfo | None:
        try:
            b = self._call("GET", owner, repo, f"/branches/{urllib.parse.quote(name, safe='')}")
        except ProviderError as exc:
            if exc.code == "NOT_FOUND":
                return None
            raise
        return BranchInfo(str(self._field(b, "name")), str(self._field(b, "commit", "sha")), bool(b.get("protected")))

    def commit(self, owner: str, repo: str, sha: str) -> CommitInfo:
        c = self._call("GET", owner, repo, f"/git/commits/{sha}")
        return CommitInfo(
            str(self._field(c, "sha")),
            str(self._field(c, "tree", "sha")),
            tuple(str(p["sha"]) for p in c.get("parents", [])),
            str(c.get("message", "")),
        )

    def tree(self, owner: str, repo: str, commit_sha: str) -> dict[str, TreeEntry]:
        tree_sha = self.commit(owner, repo, commit_sha).tree_sha
        t = self._call("GET", owner, repo, f"/git/trees/{tree_sha}?recursive=1")
        if t.get("truncated"):
            raise ProviderError("TREE_TRUNCATED", "The repository tree is too large to verify completely.")
        return {
            str(e["path"]): TreeEntry(str(e["mode"]), str(e["type"]), str(e["sha"]))
            for e in self._field(t, "tree")
            if e.get("type") in ("blob", "commit")
        }

    def create_commit(
        self, owner: str, repo: str, *, base_commit: str, changes: list[FileChange], message: str
    ) -> CommitInfo:
        base_tree = self.commit(owner, repo, base_commit).tree_sha
        entries = []
        for ch in changes:
            if ch.content is None:
                entries.append({"path": ch.path, "mode": "100644", "type": "blob", "sha": None})
                continue
            blob = self._call(
                "POST",
                owner,
                repo,
                "/git/blobs",
                {"content": base64.b64encode(ch.content).decode(), "encoding": "base64"},
            )
            entries.append({"path": ch.path, "mode": ch.mode, "type": "blob", "sha": self._field(blob, "sha")})
        tree = self._call("POST", owner, repo, "/git/trees", {"base_tree": base_tree, "tree": entries})
        c = self._call(
            "POST",
            owner,
            repo,
            "/git/commits",
            {"message": message, "tree": self._field(tree, "sha"), "parents": [base_commit]},
        )
        return CommitInfo(str(self._field(c, "sha")), str(self._field(tree, "sha")), (base_commit,), message)

    def create_branch(self, owner: str, repo: str, name: str, sha: str) -> BranchInfo:
        if self.branch(owner, repo, name) is not None:
            raise ProviderError("BRANCH_EXISTS", f"Branch {name} already exists.")
        self._call("POST", owner, repo, "/git/refs", {"ref": f"refs/heads/{name}", "sha": sha})
        return BranchInfo(name, sha, False)

    def update_branch(self, owner: str, repo: str, name: str, sha: str, *, expected_sha: str) -> BranchInfo:
        current = self.branch(owner, repo, name)
        if current is None:
            raise ProviderError("BRANCH_NOT_FOUND", f"Branch {name} does not exist.")
        if current.sha != expected_sha:
            raise ProviderError("STALE_BRANCH", "The branch moved since it was inspected.")
        if expected_sha not in self.commit(owner, repo, sha).parents:
            raise ProviderError("NOT_FAST_FORWARD", "Only fast-forward updates are allowed (no force push).")
        try:
            self._call(
                "PATCH",
                owner,
                repo,
                f"/git/refs/heads/{urllib.parse.quote(name, safe='/')}",
                {"sha": sha, "force": False},
            )
        except ProviderError as exc:
            if exc.code == "REJECTED":
                raise ProviderError("NOT_FAST_FORWARD", "GitHub refused a non-fast-forward update.") from None
            raise
        return BranchInfo(name, sha, current.protected)


def repository_provider(
    provider: str, credential_ref: str | None, *, transport: Transport | None = None, repository: str | None = None
) -> Any:
    from src.config import get_settings

    from .credentials import get_secret_provider
    from .fakes import FakeRepositoryProvider

    if provider == "fake":
        if not get_settings().delivery_fake_providers:
            raise ProviderError("PROVIDER_UNAVAILABLE", "Fake providers are disabled.")
        return FakeRepositoryProvider()
    if provider == "github":
        if credential_ref and credential_ref.startswith("github-app:"):
            # Phase 12: a short-lived installation token for exactly this repository (contents:write only).
            from .github_app import REFERENCE, load_app_credentials

            m = REFERENCE.match(credential_ref)
            if not m or not repository:
                raise ProviderError(
                    "INVALID_SECRET_REFERENCE", "GitHub App references look like github-app:<installation id>."
                )
            app_token = load_app_credentials().installation_token(m.group(1), repository=repository).token
            return (
                GitHubProvider(token=app_token, transport=transport) if transport else GitHubProvider(token=app_token)
            )
        token = get_secret_provider().resolve(credential_ref) if credential_ref else None
        return GitHubProvider(token=token, transport=transport) if transport else GitHubProvider(token=token)
    raise ProviderError("PROVIDER_UNAVAILABLE", f"Repository provider {provider!r} is not supported.")
