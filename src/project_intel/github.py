"""
Bounded public and explicitly authorized private GitHub repository access.

Security properties:
- Repository metadata uses fixed https://api.github.com endpoint templates
  from validated owner/name/ref values. Arbitrary metadata URLs are not followed.
- API redirects are refused except for a tarball destination matching the exact
  repository/commit path on https://codeload.github.com. Other redirects fail closed.
- Public requests are anonymous. Optional managed repository credentials
  are resolved server-side and sent only to the fixed GitHub API host.
- Bounded: per-import request budget, per-response size cap, timeouts;
  rate limiting surfaces as a retryable error with the reset time.
- Tarballs or configured git-tree/blob reads are pinned to the verified commit;
  source code, hooks, submodules and LFS objects are never executed/fetched recursively.
"""

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.acquisition.network import AcquisitionError
from src.acquisition.network import get as pinned_get
from src.config import get_settings

API_HOST = "api.github.com"
API_BASE = f"https://{API_HOST}"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # JSON API responses
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024  # transport ceiling; archives are further capped by the caller
ARCHIVE_HOST = "codeload.github.com"  # the only redirect target ever followed (tarball downloads)
USER_AGENT = "BuildSphere-ProjectIntelligence"


def inspect_source_url(value: str) -> urllib.parse.SplitResult:
    """Parse input without fetching it; transport remains confined to this module."""
    return urllib.parse.urlsplit(value)


_URL = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)
_REF = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")


class GitHubError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False, retry_after: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass(frozen=True)
class RepoRef:
    owner: str
    name: str

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.name}"


def parse_repository_url(url: str) -> RepoRef:
    """Accepts only https://github.com/<owner>/<repo>[.git]; everything else is rejected."""
    match = _URL.match(url.strip())
    if not match or ".." in match.group("repo") or match.group("repo") in (".", ".."):
        raise GitHubError("INVALID_REPOSITORY_URL", "Use a URL of the form https://github.com/<owner>/<repository>.")
    return RepoRef(match.group("owner"), match.group("repo"))


def validate_ref(ref: str) -> str:
    if not _REF.match(ref) or ".." in ref or ref.startswith("/") or ref.endswith("/"):
        raise GitHubError("INVALID_REF", "The branch, tag or commit reference is not valid.")
    return ref


Transport = Callable[[str, dict[str, str], float], tuple[int, dict[str, str], bytes]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follows redirects automatically: the 3xx surfaces to GitHubClient, which decides."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        return None


def urllib_transport(url: str, headers: dict[str, str], timeout: float) -> tuple[int, dict[str, str], bytes]:
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(MAX_DOWNLOAD_BYTES + 1)
            return response.status, {k.lower(): v for k, v in response.headers.items()}, body
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, exc.read(65536)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise GitHubError("GITHUB_UNREACHABLE", "GitHub could not be reached.", retryable=True) from None


def pinned_transport(url: str, headers: dict[str, str], timeout: float) -> tuple[int, dict[str, str], bytes]:
    """Default transport: fixed GitHub hosts plus pinned public DNS/TLS."""
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        raise GitHubError("ENDPOINT_NOT_ALLOWED", "Only approved GitHub HTTPS hosts are allowed.") from None
    if (
        parsed.hostname not in {API_HOST, ARCHIVE_HOST}
        or parsed.scheme != "https"
        or port not in (None, 443)
        or parsed.username
        or parsed.password
    ):
        raise GitHubError("ENDPOINT_NOT_ALLOWED", "Only approved GitHub HTTPS hosts are allowed.")
    try:
        budget = (
            MAX_RESPONSE_BYTES
            if parsed.hostname == API_HOST
            else min(MAX_DOWNLOAD_BYTES, get_settings().pi_max_archive_bytes)
        )
        result = pinned_get(url, max_bytes=budget, timeout=timeout, headers=headers, allow_query=True)
    except AcquisitionError as exc:
        raise GitHubError(
            exc.code,
            "GitHub could not be retrieved within the network safety policy.",
            retryable=exc.code in {"NETWORK_TIMEOUT", "NETWORK_UNAVAILABLE"},
        ) from None
    return result.status, result.headers, result.body


class GitHubClient:
    def __init__(
        self,
        *,
        transport: Transport | None = None,
        max_requests: int = 300,
        timeout: float = 20.0,
        token: str | None = None,
        allow_private: bool = False,
    ):
        if token and not re.fullmatch(r"[A-Za-z0-9_]{10,255}", token):
            raise GitHubError("INVALID_CREDENTIAL", "The repository credential has an unsupported format.")
        self._token, self.allow_private = token, allow_private
        self.transport = transport or pinned_transport
        self.max_requests = max_requests
        self.timeout = timeout
        self.requests = 0

    def _raw(self, path: str) -> tuple[int, dict[str, str], bytes]:
        if not path.startswith("/repos/"):
            raise GitHubError("ENDPOINT_NOT_ALLOWED", "Only repository endpoints are allowed.")
        if self.requests >= self.max_requests:
            raise GitHubError("REQUEST_BUDGET_EXHAUSTED", "The GitHub request budget for this import is used up.")
        self.requests += 1
        return self.transport(
            API_BASE + path,
            {
                "Accept": "application/vnd.github+json",
                "User-Agent": USER_AGENT,
                "X-GitHub-Api-Version": "2022-11-28",
                **({"Authorization": f"Bearer {self._token}"} if self._token else {}),
            },
            self.timeout,
        )

    @staticmethod
    def _raise_for(status: int, headers: dict[str, str]) -> None:
        if 300 <= status < 400:
            raise GitHubError("REDIRECT_REFUSED", "GitHub responded with a redirect; redirects are not followed.")
        if status in (403, 429) and (headers.get("x-ratelimit-remaining") == "0" or status == 429):
            reset = headers.get("retry-after") or headers.get("x-ratelimit-reset")
            raise GitHubError(
                "GITHUB_RATE_LIMITED",
                "GitHub rate limit reached; the import will be retried.",
                retryable=True,
                retry_after=int(reset) if reset and reset.isdigit() else None,
            )
        if status == 404:
            raise GitHubError(
                "REPOSITORY_NOT_FOUND",
                "Repository, reference or object not found (private repositories are not supported).",
            )
        if status == 409:
            raise GitHubError("REPOSITORY_EMPTY", "The repository is empty.")
        if status >= 500:
            raise GitHubError("GITHUB_UNAVAILABLE", "GitHub is unavailable.", retryable=True)
        if status != 200:
            raise GitHubError("GITHUB_ERROR", f"GitHub returned HTTP {status}.")

    def _get(self, path: str) -> Any:
        status, headers, body = self._raw(path)
        self._raise_for(status, headers)
        if len(body) > MAX_RESPONSE_BYTES:
            raise GitHubError("RESPONSE_TOO_LARGE", "A GitHub response exceeded the size limit.")
        try:
            return json.loads(body)
        except ValueError:
            raise GitHubError("GITHUB_ERROR", "GitHub returned invalid JSON.") from None

    def tarball(self, repo: RepoRef, commit_sha: str, max_bytes: int) -> bytes:
        """
        The repository at exactly `commit_sha` as a .tar.gz. GitHub answers the API
        call with one redirect to codeload.github.com; that single hop is followed
        only if it is https, to exactly that host, for this owner/repository and
        commit. Any other redirect, or a second redirect, is refused.
        """
        if not _SHA.match(commit_sha):
            raise GitHubError("GITHUB_ERROR", "Invalid commit reference.")
        status, headers, _ = self._raw(f"/repos/{repo.owner}/{repo.name}/tarball/{commit_sha}")
        if status not in (301, 302, 303, 307, 308):
            self._raise_for(status, headers)
            raise GitHubError("GITHUB_ERROR", "GitHub did not provide an archive download.")
        try:
            location = urllib.parse.urlsplit(headers.get("location", ""))
            port = location.port
        except ValueError:
            raise GitHubError("REDIRECT_REFUSED", "GitHub returned an invalid archive destination.") from None
        expected_paths = {
            f"/{repo.owner}/{repo.name}/legacy.tar.gz/{commit_sha}".lower(),
            f"/{repo.owner}/{repo.name}/tar.gz/{commit_sha}".lower(),
        }
        if (
            location.scheme != "https"
            or location.hostname != ARCHIVE_HOST
            or port not in (None, 443)
            or location.username
            or location.password
            or location.path.lower() not in expected_paths
            or location.fragment
        ):
            raise GitHubError("REDIRECT_REFUSED", "GitHub redirected to an unexpected location; it was not followed.")
        if self.requests >= self.max_requests:
            raise GitHubError("REQUEST_BUDGET_EXHAUSTED", "The GitHub request budget for this import is used up.")
        self.requests += 1
        status, headers, body = self.transport(
            urllib.parse.urlunsplit(location), {"User-Agent": USER_AGENT}, self.timeout
        )
        if status != 200:
            self._raise_for(status, headers)
            raise GitHubError("GITHUB_ERROR", f"The archive download returned HTTP {status}.")
        if len(body) > max_bytes:
            raise GitHubError("ARCHIVE_TOO_LARGE", f"The repository archive exceeds {max_bytes} bytes.")
        return body

    def repository(self, repo: RepoRef) -> dict[str, Any]:
        data = self._get(f"/repos/{repo.owner}/{repo.name}")
        if data.get("private") and not (self._token and self.allow_private):
            raise GitHubError("PRIVATE_REPOSITORY_UNSUPPORTED", "Private repositories are not supported yet.")
        return {
            "full_name": data.get("full_name"),
            "default_branch": data.get("default_branch"),
            "description": (data.get("description") or "")[:500],
            "size_kb": data.get("size"),
            "visibility": "private" if data.get("private") else "public",
        }

    def resolve_commit(self, repo: RepoRef, ref: str) -> tuple[str, str]:
        """Returns (commit sha, tree sha) for a branch, tag or sha."""
        data = self._get(f"/repos/{repo.owner}/{repo.name}/commits/{validate_ref(ref)}")
        sha, tree = data.get("sha", ""), (data.get("commit") or {}).get("tree", {}).get("sha", "")
        if not _SHA.match(sha) or not _SHA.match(tree):
            raise GitHubError("GITHUB_ERROR", "GitHub returned an invalid commit.")
        return sha, tree

    def tree(self, repo: RepoRef, tree_sha: str) -> list[dict[str, Any]]:
        """
        Blob entries of the tree. A recursive listing is tried first; if GitHub
        truncates it, subtrees are walked one request at a time within the
        request budget (bounded pagination).
        """
        data = self._get(f"/repos/{repo.owner}/{repo.name}/git/trees/{tree_sha}?recursive=1")
        if not data.get("truncated"):
            return [e for e in data.get("tree", []) if e.get("type") == "blob"]
        blobs: list[dict[str, Any]] = []
        pending: list[tuple[str, str]] = [("", tree_sha)]
        while pending:
            prefix, sha = pending.pop()
            level = self._get(f"/repos/{repo.owner}/{repo.name}/git/trees/{sha}")
            for entry in level.get("tree", []):
                path = f"{prefix}{entry.get('path', '')}"
                if entry.get("type") == "tree":
                    pending.append((f"{path}/", entry["sha"]))
                elif entry.get("type") == "blob":
                    blobs.append({**entry, "path": path})
        return blobs

    def blob(self, repo: RepoRef, sha: str) -> bytes:
        if not _SHA.match(sha):
            raise GitHubError("GITHUB_ERROR", "Invalid blob reference.")
        data = self._get(f"/repos/{repo.owner}/{repo.name}/git/blobs/{sha}")
        if data.get("encoding") != "base64":
            raise GitHubError("GITHUB_ERROR", "Unexpected blob encoding.")
        try:
            return base64.b64decode(data.get("content", ""), validate=False)
        except ValueError:
            raise GitHubError("GITHUB_ERROR", "Blob content could not be decoded.") from None
