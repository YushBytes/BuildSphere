"""Ingestion security: GitHub allowlist/redirects/rate limits/pagination, archive attacks, snapshot content rules."""

import base64
import hashlib
import io
import json
import tarfile
import zipfile

import pytest

from src.project_intel import service
from src.project_intel.archive import ArchiveError, ArchiveLimits, read_archive
from src.project_intel.github import GitHubClient, GitHubError, parse_repository_url, validate_ref

from .fixtures import SAMPLE_REPO, make_tar, make_zip

SHA = "a" * 40
TREE = "b" * 40
LIMITS = ArchiveLimits(
    max_archive_bytes=5_000_000, max_entries=200, max_entry_bytes=100_000, max_total_bytes=2_000_000, max_ratio=50
)


class FakeGitHub:
    """Serves a repository from a dict; records every URL; asserts the host/path allowlist."""

    def __init__(self, files: dict[str, str], *, truncated: bool = False, private: bool = False, overrides=None):
        self.files, self.truncated, self.private = files, truncated, private
        self.overrides = overrides or {}
        self.urls: list[str] = []

    def blob_sha(self, path: str) -> str:
        return hashlib.sha1(path.encode()).hexdigest()

    def __call__(self, url: str, headers: dict, timeout: float):
        self.urls.append(url)
        if url.startswith(f"https://codeload.github.com/acme/shop/legacy.tar.gz/{SHA}"):
            return 200, {}, self.tarball()
        assert url.startswith("https://api.github.com/repos/"), url  # nothing else is ever contacted
        path = url[len("https://api.github.com") :]
        if path == f"/repos/acme/shop/tarball/{SHA}" and path not in self.overrides:
            return 302, {"location": f"https://codeload.github.com/acme/shop/legacy.tar.gz/{SHA}"}, b""
        if path in self.overrides:
            return self.overrides[path]
        if path == "/repos/acme/shop":
            return (
                200,
                {},
                json.dumps(
                    {"full_name": "acme/shop", "default_branch": "main", "private": self.private, "size": 10}
                ).encode(),
            )
        if path.startswith("/repos/acme/shop/commits/"):
            return 200, {}, json.dumps({"sha": SHA, "commit": {"tree": {"sha": TREE}}}).encode()
        if path == f"/repos/acme/shop/git/trees/{TREE}?recursive=1":
            entries = [
                {"path": p, "type": "blob", "sha": self.blob_sha(p), "size": len(c.encode("latin-1"))}
                for p, c in self.files.items()
            ]
            return 200, {}, json.dumps({"tree": entries, "truncated": self.truncated}).encode()
        if path.startswith("/repos/acme/shop/git/trees/"):  # non-recursive walk (truncated case)
            sha = path.rsplit("/", 1)[1]
            prefix = "" if sha == TREE else next(d for d in self._dirs() if self._dir_sha(d) == sha) + "/"
            children = {}
            for p in self.files:
                if p.startswith(prefix):
                    rest = p[len(prefix) :]
                    head = rest.split("/", 1)[0]
                    children[head] = "tree" if "/" in rest else "blob"
            entries = [
                {
                    "path": name,
                    "type": kind,
                    "sha": self._dir_sha(prefix + name) if kind == "tree" else self.blob_sha(prefix + name),
                    "size": len(self.files.get(prefix + name, "").encode("latin-1")),
                }
                for name, kind in sorted(children.items())
            ]
            return 200, {}, json.dumps({"tree": entries, "truncated": False}).encode()
        if path.startswith("/repos/acme/shop/git/blobs/"):
            sha = path.rsplit("/", 1)[1]
            name, content = next((p, c) for p, c in self.files.items() if self.blob_sha(p) == sha)
            raw = content.encode("latin-1") if name.endswith(".png") else content.encode("utf-8")
            return 200, {}, json.dumps({"encoding": "base64", "content": base64.b64encode(raw).decode()}).encode()
        return 404, {}, b"{}"

    def tarball(self) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for path, content in self.files.items():
                raw = content.encode("latin-1") if path.endswith(".png") else content.encode("utf-8")
                info = tarfile.TarInfo(f"acme-shop-{SHA[:7]}/{path}")
                info.size = len(raw)
                tf.addfile(info, io.BytesIO(raw))
        return buf.getvalue()

    def _dirs(self):
        return sorted({"/".join(p.split("/")[:i]) for p in self.files for i in range(1, p.count("/") + 1)})

    @staticmethod
    def _dir_sha(d: str) -> str:
        return hashlib.sha1(("dir:" + d).encode()).hexdigest()


def _blobs(tmp_path):
    return service.BlobStore(
        "0f0f0f0f-0000-4000-8000-000000000001", "0f0f0f0f-0000-4000-8000-000000000002", root=tmp_path
    )


LIM = service.Limits(max_files=500, max_file_bytes=100_000, max_snapshot_bytes=5_000_000)


# ── GitHub ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/acme/shop",
        "https://gitlab.com/acme/shop",
        "https://github.com.evil.com/acme/shop",
        "https://api.github.com/repos/acme/shop",
        "https://github.com/acme",
        "https://github.com/acme/shop/tree/main",
        "https://github.com/acme/../etc",
        "https://user:pass@github.com/acme/shop",
        "https://github.com/-bad/shop",
        "https://github.com/acme/shop?x=1",
        "ftp://github.com/acme/shop",
        "https://github.com/acme/..",
    ],
)
def test_only_canonical_public_github_urls_are_accepted(url):
    with pytest.raises(GitHubError):
        parse_repository_url(url)


def test_valid_urls_and_refs():
    assert parse_repository_url("https://github.com/acme/shop.git").url == "https://github.com/acme/shop"
    assert validate_ref("release/1.2") == "release/1.2"
    for bad in ("../x", "a..b", "/abs", "x y", "a;b"):
        with pytest.raises(GitHubError):
            validate_ref(bad)


def test_default_tarball_import_uses_four_requests_and_the_exact_commit(tmp_path):
    fake = FakeGitHub(SAMPLE_REPO)
    meta, result = service.import_github(
        "https://github.com/acme/shop", None, _blobs(tmp_path), LIM, GitHubClient(transport=fake)
    )
    assert (meta["commit_sha"], meta["strategy"], meta["github_requests"]) == (SHA, "tarball", 4)
    assert fake.urls[-1] == f"https://codeload.github.com/acme/shop/legacy.tar.gz/{SHA}"
    paths = {f["path"]: f for f in result.files}
    assert "app/main.py" in paths and not any(p.startswith(("acme-shop", ".git/", "node_modules/")) for p in paths)
    assert paths[".env"]["content_status"] == "secret_excluded" and paths[".env"]["sha256"] is None


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/acme/shop/legacy.tar.gz/" + "a" * 40,  # other host
        "http://codeload.github.com/acme/shop/legacy.tar.gz/" + "a" * 40,  # not https
        "https://codeload.github.com/other/repo/legacy.tar.gz/" + "a" * 40,  # other repository
        "https://codeload.github.com/acme/shop/legacy.tar.gz/main",  # not the resolved commit
        "https://user@codeload.github.com/acme/shop/legacy.tar.gz/" + "a" * 40,  # credentials in URL
        "https://codeload.github.com:8443/acme/shop/legacy.tar.gz/" + "a" * 40,  # other port
        "",
    ],
)
def test_tarball_redirects_are_strictly_validated(tmp_path, location):
    fake = FakeGitHub(SAMPLE_REPO, overrides={f"/repos/acme/shop/tarball/{SHA}": (302, {"location": location}, b"")})
    with pytest.raises(service.ImportFailure) as exc:
        service.import_github("https://github.com/acme/shop", None, _blobs(tmp_path), LIM, GitHubClient(transport=fake))
    assert exc.value.code == "REDIRECT_REFUSED"
    assert not any("codeload" in u or "evil" in u for u in fake.urls)  # the redirect target was never contacted


def test_tarball_download_is_size_limited_and_a_second_redirect_is_refused(tmp_path, monkeypatch):
    client = GitHubClient(transport=FakeGitHub(SAMPLE_REPO))
    with pytest.raises(GitHubError) as exc:
        client.tarball(parse_repository_url("https://github.com/acme/shop"), SHA, max_bytes=10)
    assert exc.value.code == "ARCHIVE_TOO_LARGE"
    fake = FakeGitHub(SAMPLE_REPO)
    original = fake.__call__

    def hop(url, headers, timeout):
        if url.startswith("https://codeload.github.com/"):
            fake.urls.append(url)
            return 302, {"location": "https://evil.example/x"}, b""
        return original(url, headers, timeout)

    with pytest.raises(GitHubError) as exc:
        GitHubClient(transport=hop).tarball(parse_repository_url("https://github.com/acme/shop"), SHA, 10_000_000)
    assert exc.value.code == "REDIRECT_REFUSED" and not any("evil" in u for u in fake.urls)


def test_api_strategy_records_the_exact_commit_and_never_downloads_excluded_files(tmp_path):
    fake = FakeGitHub(SAMPLE_REPO)
    meta, result = service.import_github(
        "https://github.com/acme/shop", None, _blobs(tmp_path), LIM, GitHubClient(transport=fake), strategy="api"
    )
    assert (meta["commit_sha"], meta["default_branch"], meta["ref"]) == (SHA, "main", "main")
    downloaded = {u.rsplit("/", 1)[1] for u in fake.urls if "/git/blobs/" in u}
    for never in (".env", ".git/config", "node_modules/left-pad/index.js", "static/logo.png"):
        assert fake.blob_sha(never) not in downloaded, never
    paths = {f["path"]: f for f in result.files}
    assert paths[".env"]["content_status"] == "secret_excluded" and paths[".env"]["sha256"] is None
    assert ".git/config" not in paths and "node_modules/left-pad/index.js" not in paths


def test_truncated_trees_are_walked_with_bounded_requests(tmp_path):
    files = {"a/b/c.py": "x = 1\n", "a/d.py": "y = 2\n", "e.py": "z = 3\n"}
    fake = FakeGitHub(files, truncated=True)
    _, result = service.import_github(
        "https://github.com/acme/shop", "main", _blobs(tmp_path), LIM, GitHubClient(transport=fake), strategy="api"
    )
    assert sorted(f["path"] for f in result.files) == ["a/b/c.py", "a/d.py", "e.py"]
    with pytest.raises(service.ImportFailure) as exc:
        service.import_github(
            "https://github.com/acme/shop",
            "main",
            _blobs(tmp_path),
            LIM,
            GitHubClient(transport=FakeGitHub(files, truncated=True), max_requests=4),
            strategy="api",
        )
    assert exc.value.code == "REQUEST_BUDGET_EXHAUSTED"


@pytest.mark.parametrize(
    "response,code,retryable",
    [
        ((301, {"location": "https://evil.example/x"}, b""), "REDIRECT_REFUSED", False),
        ((403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1700000000"}, b"{}"), "GITHUB_RATE_LIMITED", True),
        ((429, {"retry-after": "60"}, b"{}"), "GITHUB_RATE_LIMITED", True),
        ((404, {}, b"{}"), "REPOSITORY_NOT_FOUND", False),
        ((502, {}, b""), "GITHUB_UNAVAILABLE", True),
        ((200, {}, b"not json"), "GITHUB_ERROR", False),
    ],
)
def test_github_errors_are_classified(tmp_path, response, code, retryable):
    fake = FakeGitHub(SAMPLE_REPO, overrides={"/repos/acme/shop": response})
    with pytest.raises(service.ImportFailure) as exc:
        service.import_github("https://github.com/acme/shop", None, _blobs(tmp_path), LIM, GitHubClient(transport=fake))
    assert (exc.value.code, exc.value.retryable) == (code, retryable)


def test_private_repositories_are_refused(tmp_path):
    with pytest.raises(service.ImportFailure) as exc:
        service.import_github(
            "https://github.com/acme/shop",
            None,
            _blobs(tmp_path),
            LIM,
            GitHubClient(transport=FakeGitHub(SAMPLE_REPO, private=True)),
        )
    assert exc.value.code == "PRIVATE_REPOSITORY_UNSUPPORTED"


def test_the_real_transport_never_follows_redirects_itself():
    from src.project_intel.github import _NoRedirect

    # urllib then surfaces the 3xx as a response; GitHubClient decides (and refuses all but one validated hop).
    assert _NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://evil.example/") is None
    client = GitHubClient(transport=lambda *a: (302, {"location": "https://evil.example/"}, b""))
    with pytest.raises(GitHubError) as exc:
        client.repository(parse_repository_url("https://github.com/acme/shop"))
    assert exc.value.code == "REDIRECT_REFUSED"


def test_client_only_builds_repository_endpoints():
    client = GitHubClient(transport=lambda *a: (200, {}, b"{}"))
    with pytest.raises(GitHubError):
        client._get("/user")


# ── Archives ────────────────────────────────────────────────────────────────


def test_zip_import_strips_the_common_root_and_skips_excluded_dirs(tmp_path):
    data = make_zip(SAMPLE_REPO)
    meta, result = service.import_archive(data, _blobs(tmp_path), LIM)
    paths = {f["path"] for f in result.files}
    assert "app/main.py" in paths and not any(p.startswith(("shop-main/", ".git/", "node_modules/")) for p in paths)
    assert meta["archive_sha256"] == hashlib.sha256(data).hexdigest()


def _zip_with(name: str, content: bytes = b"x", mode: int | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo(name)
        if mode is not None:
            info.external_attr = mode << 16
        zf.writestr(info, content)
    return buf.getvalue()


@pytest.mark.parametrize("name", ["../evil.py", "a/../../evil.py", "/etc/passwd", "C:/win.ini"])
def test_zip_path_traversal_is_rejected(name):
    with pytest.raises(ArchiveError) as exc:
        read_archive(_zip_with(name), LIMITS)
    assert exc.value.code == "UNSAFE_PATH"


@pytest.mark.parametrize("name", ["a\\b.py", "a/\x00b.py", "a/\x1bb.py", "", "x" * 501, "a/./../..", "./."])
def test_unsafe_entry_names_are_rejected_directly(name):
    # Python's zipfile already normalizes some of these when reading on Windows, so the validator is tested directly.
    from src.project_intel.archive import safe_path

    with pytest.raises(ArchiveError):
        safe_path(name)


def test_zip_symlinks_are_rejected():
    with pytest.raises(ArchiveError) as exc:
        read_archive(_zip_with("link", b"/etc/passwd", mode=0o120777), LIMITS)
    assert exc.value.code == "UNSAFE_ENTRY"


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.FIFOTYPE])
def test_tar_links_and_special_files_are_rejected(kind):
    info = tarfile.TarInfo("repo/evil")
    info.type = kind
    info.linkname = "/etc/passwd"
    with pytest.raises(ArchiveError) as exc:
        read_archive(make_tar([info]), LIMITS)
    assert exc.value.code == "UNSAFE_ENTRY"


def test_tar_traversal_is_rejected_and_regular_tar_works():
    bad = tarfile.TarInfo("../../evil.py")
    bad.size = 1
    with pytest.raises(ArchiveError):
        read_archive(make_tar([bad], {"../../evil.py": b"x"}), LIMITS)
    ok = tarfile.TarInfo("repo/app.py")
    ok.size = 6
    entries = read_archive(make_tar([ok], {"repo/app.py": b"x = 1\n"}, gz=False), LIMITS)
    assert [(e.path, e.data) for e in entries] == [("app.py", b"x = 1\n")]


def test_zip_bombs_are_stopped_by_the_ratio_and_total_limits():
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(30):
            zf.writestr(f"f{i}.txt", b"0" * 90_000)  # ~2.7 MB that compresses to almost nothing
    with pytest.raises(ArchiveError) as exc:
        read_archive(bomb.getvalue(), LIMITS)
    assert exc.value.code in ("COMPRESSION_RATIO_EXCEEDED", "UNCOMPRESSED_TOO_LARGE")


def test_entry_count_size_format_and_duplicates():
    many = io.BytesIO()
    with zipfile.ZipFile(many, "w") as zf:
        for i in range(201):
            zf.writestr(f"f{i}.txt", b"x")
    with pytest.raises(ArchiveError, match="entries"):
        read_archive(many.getvalue(), LIMITS)
    big = read_archive(_zip_with("big.py", b"x" * 100_001), LIMITS)
    assert big[0].data is None and big[0].size == 100_001  # recorded, content dropped
    for data in (b"plain text", b"PK\x03\x04garbage"):
        with pytest.raises(ArchiveError):
            read_archive(data, LIMITS)
    with pytest.raises(ArchiveError, match="exceeds"):
        read_archive(b"PK\x03\x04" + b"0" * 5_000_001, LIMITS)


def test_snapshot_limits(tmp_path):
    with pytest.raises(service.ImportFailure) as exc:
        service.ingest(
            [(f"f{i}.py", b"x", 1) for i in range(3)],
            _blobs(tmp_path),
            service.Limits(max_files=2, max_file_bytes=10, max_snapshot_bytes=100),
        )
    assert exc.value.code == "TOO_MANY_FILES"
    with pytest.raises(service.ImportFailure) as exc:
        service.ingest(
            [("a.py", b"x" * 8, 8), ("b.py", b"y" * 8, 8)],
            _blobs(tmp_path),
            service.Limits(max_files=10, max_file_bytes=10, max_snapshot_bytes=10),
        )
    assert exc.value.code == "SNAPSHOT_TOO_LARGE"


def test_blob_store_detects_tampering(tmp_path):
    blobs = _blobs(tmp_path)
    sha = blobs.put(b"original")
    (blobs.base / f"repository-blobs/{sha[:2]}/{sha}").write_bytes(b"tampered")
    with pytest.raises(service.ImportFailure) as exc:
        blobs.get(sha, 1000)
    assert exc.value.code == "SNAPSHOT_INTEGRITY_FAILED"


def test_manifests_are_order_independent_and_content_sensitive(tmp_path):
    a = service.ingest([("x.py", b"1", 1), ("y.py", b"2", 1)], _blobs(tmp_path), LIM).files
    b = service.ingest([("y.py", b"2", 1), ("x.py", b"1", 1)], _blobs(tmp_path), LIM).files
    c = service.ingest([("x.py", b"1", 1), ("y.py", b"3", 1)], _blobs(tmp_path), LIM).files
    assert service.manifest_sha256(a) == service.manifest_sha256(b) != service.manifest_sha256(c)
