"""
Project Intelligence pipeline (Phase 5): ingestion into immutable snapshots,
then deterministic analysis steps. Pure domain logic: Boom handlers in
src/workflows call these functions; nothing here schedules work.

File contents live in a tenant-scoped, content-addressed blob store under
WORKSPACE_ROOT (orgs/<org>/projects/<project>/repository-blobs/…), written
atomically and re-hashed on every read. Identical files across snapshots
are stored once; a snapshot is identified by the hash of its manifest.
"""

import gzip
import hashlib
import json
import posixpath
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.config import get_settings
from src.intelligence.contracts import canonical_bytes, sha256_hex
from src.platform.workspace import project_root, read_file_contained, write_content_addressed

from . import analyzers, dependencies, inventory
from .archive import ArchiveEntry, ArchiveLimits, read_archive
from .github import GitHubClient, GitHubError, parse_repository_url
from .module_resolution import aliases

DEEP_LANGUAGES = frozenset({"python", "javascript", "typescript", "sql"})
STATIC_LANGUAGES = inventory.SOURCE_LANGS | DEEP_LANGUAGES | {"shell", "html"}


class ImportFailure(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class Limits:
    max_files: int
    max_file_bytes: int
    max_snapshot_bytes: int

    @classmethod
    def from_settings(cls) -> "Limits":
        s = get_settings()
        return cls(s.pi_max_files, s.pi_max_file_bytes, s.pi_max_snapshot_bytes)


def archive_limits() -> ArchiveLimits:
    s = get_settings()
    return ArchiveLimits(
        max_archive_bytes=s.pi_max_archive_bytes,
        max_entries=s.pi_max_archive_entries,
        max_entry_bytes=s.pi_max_file_bytes,
        max_total_bytes=s.pi_max_uncompressed_bytes,
        max_ratio=s.pi_max_compression_ratio,
    )


class BlobStore:
    """Content-addressed, tenant-scoped storage for repository file contents."""

    def __init__(self, organization_id: str, project_id: str, root: Path | None = None):
        self.base = project_root(Path(root or get_settings().workspace_root), organization_id, project_id)

    @staticmethod
    def _rel(sha: str) -> str:
        return f"repository-blobs/{sha[:2]}/{sha}"

    def put(self, data: bytes) -> str:
        sha = hashlib.sha256(data).hexdigest()
        target = self.base / self._rel(sha)
        try:
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
                return sha
        except OSError:
            pass  # another writer is publishing the same blob right now; the tolerant write below settles it
        write_content_addressed(self.base, self._rel(sha), data, sha)
        return sha

    def get(self, sha: str, max_bytes: int) -> bytes:
        data = read_file_contained(self.base, self._rel(sha), max_bytes=max_bytes)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ImportFailure("SNAPSHOT_INTEGRITY_FAILED", "Stored file content failed integrity verification.")
        return data


@dataclass
class IngestResult:
    files: list[dict[str, Any]] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    total_bytes: int = 0


def _line_count(data: bytes) -> int:
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def ingest(
    entries: Iterable[tuple[str, bytes | None, int]],
    blobs: BlobStore,
    limits: Limits,
    check: Callable[[], None] | None = None,
) -> IngestResult:
    """Classifies and stores files. Excluded directories are skipped; secret-bearing files are listed, not read."""
    result = IngestResult()
    seen: set[str] = set()
    for path, data, size in entries:
        if check is not None:
            check()  # cooperative cancellation / deadline
        path = posixpath.normpath(path)
        if path in seen:
            continue
        if inventory.excluded_directory(path):
            result.skipped["excluded_directory"] += 1
            continue
        if len(result.files) >= limits.max_files:
            raise ImportFailure("TOO_MANY_FILES", f"The repository has more than {limits.max_files} files to analyze.")
        too_large = data is None or size > limits.max_file_bytes
        info = inventory.inspect(path, None if too_large else data, too_large=too_large)
        record: dict[str, Any] = {
            "path": path,
            "size_bytes": size,
            "language": info.language,
            "category": info.category,
            "sha256": None,
            "line_count": None,
            "content_status": info.excluded_reason or "stored",
        }
        if info.excluded_reason is None and data is not None:
            result.total_bytes += len(data)
            if result.total_bytes > limits.max_snapshot_bytes:
                raise ImportFailure("SNAPSHOT_TOO_LARGE", "The repository exceeds the snapshot size limit.")
            record["sha256"] = blobs.put(data)
            record["line_count"] = _line_count(data)
        else:
            result.skipped[info.excluded_reason or "unread"] += 1
        seen.add(path)
        result.files.append(record)
    result.files.sort(key=lambda f: f["path"])
    return result


def manifest_document(files: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema": "buildsphere.repository-manifest/1",
        "files": [
            {"path": f["path"], "sha256": f["sha256"], "size": f["size_bytes"], "status": f["content_status"]}
            for f in sorted(files, key=lambda f: f["path"])
        ],
    }


def manifest_sha256(files: list[dict[str, Any]]) -> str:
    return sha256_hex(manifest_document(files))


def import_github(
    url: str,
    ref: str | None,
    blobs: BlobStore,
    limits: Limits,
    client: GitHubClient,
    check: Callable[[], None] | None = None,
    strategy: str = "tarball",
    expected_commit_sha: str | None = None,
) -> tuple[dict[str, Any], IngestResult]:
    """
    tarball (default): one archive of exactly the resolved commit, read by the same safe archive reader as
    uploads (4 GitHub requests in total). api: the git tree plus one blob request per file, for small
    repositories (it fits the request budget and unauthenticated rate limits only for small trees).
    """
    from .archive import ArchiveError

    try:
        repo = parse_repository_url(url)
        meta = client.repository(repo)
        selected = expected_commit_sha or ref or meta["default_branch"]
        if not selected:
            raise ImportFailure("REPOSITORY_EMPTY", "The repository has no default branch.")
        commit_sha, tree_sha = client.resolve_commit(repo, selected)
        if expected_commit_sha and commit_sha != expected_commit_sha:
            raise ImportFailure("SOURCE_REVISION_CHANGED", "The resolved revision does not match the verified commit.")
        if strategy == "tarball":
            arch_limits = archive_limits()
            data = client.tarball(repo, commit_sha, arch_limits.max_archive_bytes)
            try:
                archive_entries = read_archive(data, arch_limits, check=check)
            except ArchiveError as exc:
                raise ImportFailure(exc.code, exc.message) from None
            result = ingest(((e.path, e.data, e.size) for e in archive_entries), blobs, limits, check)
        else:
            result = _ingest_tree(repo, client.tree(repo, tree_sha), client, blobs, limits, check)
    except GitHubError as exc:
        raise ImportFailure(exc.code, exc.message, retryable=exc.retryable) from None
    return {
        "source_type": "github",
        "repository_url": repo.url,
        "default_branch": meta["default_branch"],
        "ref": ref or meta["default_branch"] or selected,
        "commit_sha": commit_sha,
        "github_requests": client.requests,
        "strategy": strategy,
        "visibility": meta.get("visibility", "public"),
    }, result


def _ingest_tree(
    repo: Any,
    entries: list[dict[str, Any]],
    client: GitHubClient,
    blobs: BlobStore,
    limits: Limits,
    check: Callable[[], None] | None,
) -> IngestResult:
    """api strategy: download only files that will be read; secret-bearing, binary and oversized ones are listed."""

    def files() -> Iterable[tuple[str, bytes | None, int]]:
        for entry in sorted(entries, key=lambda e: e["path"]):
            path, size = entry["path"], int(entry.get("size") or 0)
            if (
                inventory.excluded_directory(path)
                or inventory.is_secret_bearing(path)
                or size > limits.max_file_bytes
                or inventory.is_binary(path, None)
            ):
                yield path, None, size  # listed in the inventory, never downloaded
            else:
                yield path, client.blob(repo, entry["sha"]), size

    return ingest(files(), blobs, limits, check)


def import_archive(
    data: bytes, blobs: BlobStore, limits: Limits, check: Callable[[], None] | None = None
) -> tuple[dict[str, Any], IngestResult]:
    from .archive import ArchiveError

    try:
        entries: list[ArchiveEntry] = read_archive(data, archive_limits(), check=check)
    except ArchiveError as exc:
        raise ImportFailure(exc.code, exc.message) from None
    result = ingest(((e.path, e.data, e.size) for e in entries), blobs, limits, check)
    return {"source_type": "archive", "archive_sha256": hashlib.sha256(data).hexdigest()}, result


# ── analysis steps (pure functions of stored content) ───────────────────────


def static_payload_limit() -> int:
    """Bound intermediate fact/configuration amplification before accumulating a whole project."""
    return min(get_settings().pi_max_report_bytes, 32 * 1024 * 1024)


def _text(blobs: BlobStore, f: dict[str, Any]) -> str | None:
    if f["content_status"] != "stored" or not f["sha256"]:
        return None
    return blobs.get(f["sha256"], get_settings().pi_max_file_bytes).decode("utf-8")


def static_analysis(
    files: list[dict[str, Any]],
    blobs: BlobStore,
    check: Callable[[], None] | None = None,
    *,
    previous: list[dict[str, Any]] | None = None,
    metrics: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    out = []
    payload_bytes = 2
    payload_limit = static_payload_limit()
    prior = {item["path"]: item for item in previous or [] if "file_parse_key" in item}
    configs = {
        file["path"]: _text(blobs, file) or ""
        for file in files
        if posixpath.basename(file["path"]) in {"tsconfig.json", "jsconfig.json"}
    }
    for f in files:
        if check:
            check()
        api_document = posixpath.basename(f["path"]).lower() in {
            "openapi.json",
            "openapi.yaml",
            "openapi.yml",
            "swagger.json",
            "swagger.yaml",
            "swagger.yml",
        }
        if (f["language"] not in STATIC_LANGUAGES and not api_document) or f["category"] in (
            "generated",
            "static_asset",
        ):
            continue
        if f["content_status"] != "stored" or not f["sha256"]:
            continue
        content = blobs.get(f["sha256"], get_settings().pi_max_file_bytes)
        key = [analyzers.ANALYZER_VERSION, f["sha256"], f["language"], f["category"]]
        cached = prior.get(f["path"], {})
        reused = cached.get("file_parse_key") == key and not cached.get("error")
        if reused:
            parsed = {**cached}
        else:
            parsed = analyzers.analyze_file(f["path"], f["language"], content.decode("utf-8"))
            parsed["file_parse_key"] = key
        if metrics is not None:
            metric = "reused_files" if reused else "parsed_files"
            metrics[metric] = metrics.get(metric, 0) + 1
        if f["language"] in {"javascript", "typescript"}:
            parsed["module_aliases"] = aliases(configs, f["path"])
        payload_bytes += len(canonical_bytes(parsed)) + 1
        if payload_bytes > payload_limit:
            raise ImportFailure(
                "ANALYSIS_LIMIT_EXCEEDED",
                f"Structured source facts exceed the {payload_limit}-byte intermediate analysis limit.",
            )
        out.append(parsed)
    return out


def dependency_analysis(files: list[dict[str, Any]], blobs: BlobStore) -> list[dict[str, Any]]:
    out = []
    for f in files:
        name = posixpath.basename(f["path"]).lower()
        if f["category"] != "dependencies" and name != "setup.py" and not name.endswith(".csproj"):
            continue
        text = _text(blobs, f)
        if text is None:
            continue
        result = dependencies.analyze_manifest(f["path"], text)
        if result is not None:
            out.append(result)
    return out


def api_and_database(static: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "routes": [{**r, "file": f["path"]} for f in static for r in f["routes"]],
        "models": [{**m, "file": f["path"]} for f in static for m in f["models"]],
        "migrations": [{**f["migration"], "file": f["path"]} for f in static if f.get("migration")],
    }


def text_files(files: list[dict[str, Any]], blobs: BlobStore) -> dict[str, str]:
    """Texts scanned for secret-like values (secret-bearing files are never read)."""
    out = {}
    for f in files:
        if f["category"] in ("static_asset", "generated") or f["language"] in ("binary", "lockfile"):
            continue
        text = _text(blobs, f)
        if text is not None:
            out[f["path"]] = text
    return out


# ── step payload encoding (intermediate results stored as gzip JSON artifacts) ──


def encode(payload: Any) -> bytes:
    return gzip.compress(canonical_bytes(payload), mtime=0)


def decode(data: bytes) -> Any:
    return json.loads(gzip.decompress(data))
