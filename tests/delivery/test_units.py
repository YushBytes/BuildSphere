"""Delivery Platform units: no database, no network, no live providers (the GitHub adapter runs on a recorder)."""

import base64
import hashlib
import json
from datetime import UTC, datetime

import pytest

from src.delivery import build, changeset, eligibility, health, release
from src.delivery.contracts import STATES, TRANSITIONS, DeliveryError, IllegalTransition, check_transition
from src.delivery.credentials import DevEnvSecretProvider, DisabledSecretProvider, validate_locator
from src.delivery.github import GitHubProvider
from src.delivery.policy import DEFAULT_POLICY, DeliveryPolicy
from src.delivery.providers import FileChange, ProviderError, TreeEntry, git_blob_sha

# ── state machine ────────────────────────────────────────────────────────────


def test_state_machine_is_closed_and_complete():
    assert len(STATES) == 22 and set(TRANSITIONS) == set(STATES)
    for src, targets in TRANSITIONS.items():
        assert targets <= set(STATES), src
    assert TRANSITIONS["CANCELLED"] == frozenset()
    with pytest.raises(IllegalTransition):
        check_transition("CREATED", "PUSHED")  # nothing skips validation and approval
    with pytest.raises(IllegalTransition):
        check_transition("READY", "PREPARING")  # no write without APPROVED
    with pytest.raises(IllegalTransition):
        check_transition("ARTIFACT_READY", "DEPLOYED")  # no deployment without DEPLOYING
    check_transition("AWAITING_APPROVAL", "APPROVED")


def test_policy_fixed_rules():
    assert DEFAULT_POLICY.allow_default_branch is False and DEFAULT_POLICY.allow_gate_waiver is False
    assert DEFAULT_POLICY.allowed_repositories == [] and DEFAULT_POLICY.allowed_environments == []
    with pytest.raises(ValueError):
        DeliveryPolicy.model_validate({"allow_binary": True})
    with pytest.raises(ValueError):
        DeliveryPolicy.model_validate({"force_push": True})


# ── change sets ──────────────────────────────────────────────────────────────


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _cs(
    source: dict[str, bytes],
    base: dict[str, bytes],
    target: dict[str, bytes] | None = None,
    modes: dict[str, str] | None = None,
    **policy,
):
    store = {_sha(v): v for v in [*source.values(), *base.values()]}
    tgt = base if target is None else target
    tree = {p: TreeEntry((modes or {}).get(p, "100644"), "blob", git_blob_sha(v)) for p, v in tgt.items()}
    for p, m in (modes or {}).items():
        if p not in tree:
            tree[p] = TreeEntry(m, "blob", "0" * 40)
    return changeset.compute(
        source={p: _sha(v) for p, v in source.items()},
        base={p: _sha(v) for p, v in base.items()},
        read=lambda s: store[s],
        target_tree=tree,
        policy={**DEFAULT_POLICY.view(), **policy},
        identity={
            "case_id": "c1",
            "revision_sha256": "r",
            "repository": "a/b",
            "branch": "buildsphere/x",
            "branch_mode": "new",
            "target_head_sha": "h",
            "commit_message": "m",
        },
    )


BASE = {"app/a.py": b"x = 1\n", "README.md": b"# r\n"}


def test_changeset_modify_create_and_stable_hash():
    doc = _cs({**BASE, "app/a.py": b"x = 2\n", "app/b.py": b"y = 1\n"}, BASE)
    assert doc["summary"]["modify"] == 1 and doc["summary"]["create"] == 1 and not doc["problems"]
    again = _cs({**BASE, "app/a.py": b"x = 2\n", "app/b.py": b"y = 1\n"}, BASE)
    assert doc["changeset_sha256"] == again["changeset_sha256"] == changeset.changeset_hash(doc)
    assert "-x = 1" in doc["diffs"]["app/a.py"] and "+x = 2" in doc["diffs"]["app/a.py"]


def test_changeset_conflicts_and_already_applied():
    target = {**BASE, "app/a.py": b"x = 99\n"}
    doc = _cs({**BASE, "app/a.py": b"x = 2\n"}, BASE, target)
    assert doc["conflicts"][0]["path"] == "app/a.py"
    applied = _cs({**BASE, "app/a.py": b"x = 2\n"}, BASE, {**BASE, "app/a.py": b"x = 2\n"})
    assert applied["files"][0]["status"] == "already_applied"
    assert applied["problems"][0]["code"] == "NOTHING_TO_DELIVER"
    exists = _cs({**BASE, "new.py": b"a\n"}, BASE, {**BASE, "new.py": b"other\n"})
    assert exists["conflicts"][0]["reason"] == "the path exists in the target"


def test_changeset_refuses_unsafe_paths_symlinks_binary_secrets_and_deletes():
    assert _cs({**BASE, "../evil.py": b"a\n"}, BASE)["problems"][0]["path"] == "../evil.py"
    assert _cs({**BASE, ".git/config": b"a\n"}, BASE)["problems"]
    linked = _cs({**BASE, "lib/x.py": b"a\n"}, BASE, modes={"lib": "120000"})
    assert linked["problems"][0]["code"] == "SYMLINK_IN_TARGET"
    sub = _cs({**BASE, "vendor/m/x.py": b"a\n"}, BASE, modes={"vendor/m": "160000"})
    assert sub["problems"][0]["code"] == "SYMLINK_IN_TARGET"
    assert _cs({**BASE, "img.bin": b"\x00\x01"}, BASE)["problems"][0]["code"] == "BINARY_NOT_SUPPORTED"
    secret = _cs({**BASE, "s.py": b'K = "AKIAABCDEFGHIJKLMNOP"\n'}, BASE)
    assert secret["problems"][0]["code"] == "SECRET_DETECTED" and "AKIA" not in json.dumps(secret["problems"])
    delete = _cs({"app/a.py": BASE["app/a.py"]}, BASE)
    assert delete["problems"][0]["code"] == "DELETIONS_NOT_ALLOWED"
    assert _cs({"app/a.py": BASE["app/a.py"]}, BASE, allow_deletions=True)["summary"]["delete"] == 1


def test_changeset_limits():
    many = {f"f{i}.py": b"a\n" for i in range(5)}
    assert any(p["code"] == "TOO_MANY_FILES" for p in _cs({**BASE, **many}, BASE, max_files=3)["problems"])
    big = _cs({**BASE, "big.py": b"a" * 2048 + b"\n"}, BASE, max_change_bytes=1024)
    assert any(p["code"] == "CHANGE_TOO_LARGE" for p in big["problems"])


# ── eligibility ──────────────────────────────────────────────────────────────


def _elig(**kw):
    args = {
        "quality": {
            "id": "q",
            "status": "completed",
            "profile_id": "standard",
            "gate_outcome": "PASS",
            "revision_sha256": "r",
        },
        "manifest_ok": True,
        "manifest_problem": None,
        "recovery": None,
        "policy": {**DEFAULT_POLICY.view(), "allowed_repositories": ["a/b"]},
        "repository": {"full_name": "a/b", "default_branch": "main", "status": "active"},
        "branch": "buildsphere/delivery-1",
        "branch_mode": "new",
        "branch_info": None,
        "waiver_reason": None,
    }
    args.update(kw)
    return eligibility.evaluate(**args)


def test_eligibility_rules():
    assert _elig()["eligible"]
    for gate in ("FAIL", "BLOCKED", "INCOMPLETE"):
        out = _elig(
            quality={
                "id": "q",
                "status": "completed",
                "profile_id": "standard",
                "gate_outcome": gate,
                "revision_sha256": "r",
            }
        )
        assert not out["eligible"] and out["problems"][0]["code"] == "QUALITY_GATE_NOT_PASSED"
    quick = _elig(
        quality={
            "id": "q",
            "status": "completed",
            "profile_id": "quick",
            "gate_outcome": "PASS",
            "revision_sha256": "r",
        }
    )
    assert quick["problems"][0]["code"] == "QUALITY_PROFILE_INSUFFICIENT"
    assert _elig(manifest_ok=False)["problems"][0]["code"] == "SOURCE_REVISION_INVALID"
    rec = {
        "id": "rc",
        "state": "REPAIR_FAILED",
        "verification_quality_run_id": "q",
        "repaired_revision_sha256": "r",
        "approval_valid": True,
    }
    assert _elig(recovery=rec)["problems"][0]["code"] == "RECOVERY_NOT_VERIFIED"
    ok_rec = {**rec, "state": "VERIFIED"}
    assert _elig(recovery=ok_rec)["eligible"]
    assert not _elig(recovery={**ok_rec, "repaired_revision_sha256": "other"})["eligible"]
    assert not _elig(recovery={**ok_rec, "approval_valid": False})["eligible"]
    codes = {
        p["code"]
        for p in _elig(branch="main", branch_mode="existing", branch_info={"sha": "s", "protected": True})["problems"]
    }
    assert "DEFAULT_BRANCH_NOT_ALLOWED" in codes
    assert _elig(branch_info={"sha": "s", "protected": False})["problems"][0]["code"] == "BRANCH_EXISTS"


def test_waiver_only_with_policy():
    failing = {
        "id": "q",
        "status": "completed",
        "profile_id": "standard",
        "gate_outcome": "FAIL",
        "revision_sha256": "r",
    }
    assert not _elig(quality=failing, waiver_reason="x" * 30)["eligible"]
    waived = _elig(
        quality=failing,
        waiver_reason="x" * 30,
        policy={**DEFAULT_POLICY.view(), "allowed_repositories": ["a/b"], "allow_gate_waiver": True},
    )
    assert waived["eligible"] and waived["waiver_used"]


# ── releases ─────────────────────────────────────────────────────────────────


def test_release_versions_and_identity():
    sha = "abcdef1234567890" * 2 + "abcdefgh"
    assert (
        release.version({"version_policy": "commit"}, commit_sha=sha, requested=None, existing=set())
        == "commit-abcdef123456"
    )
    when = datetime(2026, 12, 5, tzinfo=UTC)
    assert (
        release.version({"version_policy": "date"}, commit_sha=sha, requested=None, existing={"2026.12.05.1"}, now=when)
        == "2026.12.05.2"
    )
    pol = {"version_policy": "explicit", "explicit_version_pattern": DEFAULT_POLICY.explicit_version_pattern}
    assert release.version(pol, commit_sha=sha, requested="v1.2.3", existing=set()) == "v1.2.3"
    for bad in (None, "latest"):
        with pytest.raises(DeliveryError):
            release.version(pol, commit_sha=sha, requested=bad, existing=set())
    with pytest.raises(DeliveryError):
        release.version(pol, commit_sha=sha, requested="v1.2.3", existing={"v1.2.3"})
    with pytest.raises(DeliveryError):
        release.version({"version_policy": "commit"}, commit_sha=sha, requested="v9", existing=set())
    assert release.identity("p", sha, "r") == release.identity("p", sha, "r") != release.identity("p", sha, "r2")


# ── health / SSRF ────────────────────────────────────────────────────────────


def _public(host, port):
    return ["93.184.216.34"]


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://app.example.com/h", "INSECURE_URL"),
        ("https://user:pw@app.example.com/h", "INVALID_URL"),
        ("https://app.example.com:22/h", "PORT_NOT_ALLOWED"),
        ("https://other.example.com/h", "HOST_NOT_ALLOWED"),
        ("file:///etc/passwd", "INSECURE_URL"),
    ],
)
def test_health_url_validation(url, code):
    with pytest.raises(health.HealthError) as exc:
        health.validate_url(url, ["app.example.com"], _public)
    assert exc.value.code == code


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1", "::1", "fd00::1", "0.0.0.0", "100.64.0.1"]
)
def test_health_refuses_non_public_resolution(address):
    with pytest.raises(health.HealthError) as exc:
        health.validate_url("https://app.example.com/h", ["app.example.com"], lambda h, p: [address])
    assert exc.value.code == "ADDRESS_NOT_ALLOWED"


def test_health_refuses_ip_literals_and_redirects_and_pins_address():
    with pytest.raises(health.HealthError):
        health.validate_url("https://93.184.216.34/h", ["93.184.216.34"], _public)
    seen = []

    def fetch(host, address, port, path, timeout):
        seen.append(address)
        return health.HttpResult(302, b"")

    out = health.check("https://app.example.com/h", ["app.example.com"], resolver=_public, fetch=fetch)
    assert out["code"] == "REDIRECT_REFUSED" and not out["healthy"] and seen == ["93.184.216.34"]
    ok = health.check(
        "https://app.example.com/h",
        ["app.example.com"],
        resolver=_public,
        fetch=lambda *a: health.HttpResult(200, b"ok"),
    )
    assert ok["healthy"] and ok["available"]
    blocked = health.check("https://app.example.com/h", ["app.example.com"], resolver=lambda h, p: ["10.0.0.1"])
    assert blocked["available"] is False and blocked["code"] == "ADDRESS_NOT_ALLOWED"


# ── credentials ──────────────────────────────────────────────────────────────


def test_secret_providers_fail_closed_and_enforce_the_dev_prefix(monkeypatch):
    with pytest.raises(ProviderError) as exc:
        DisabledSecretProvider().resolve("env:BUILDSPHERE_DEV_SECRET_X")
    assert exc.value.code == "SECRET_PROVIDER_UNAVAILABLE"
    dev = DevEnvSecretProvider()
    monkeypatch.setenv("BUILDSPHERE_DEV_SECRET_X", "v")
    monkeypatch.setenv("GEMINI_API_KEY", "must-not-be-readable")
    assert dev.resolve("env:BUILDSPHERE_DEV_SECRET_X") == "v"
    for locator in ("env:GEMINI_API_KEY", "env:DATABASE_URL", "BUILDSPHERE_DEV_SECRET_X", "env:buildsphere_dev_x"):
        with pytest.raises(ProviderError):
            dev.resolve(locator)
    with pytest.raises(ProviderError):
        validate_locator("vault", "not-a-vault-ref")
    validate_locator("vault", "vault:team/app/api")


def test_production_refuses_fake_providers_and_dev_secrets(monkeypatch):
    from src import config

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DELIVERY_FAKE_PROVIDERS", "true")
    with pytest.raises(ValueError, match="DELIVERY_FAKE_PROVIDERS"):
        config._delivery("production")
    monkeypatch.setenv("DELIVERY_FAKE_PROVIDERS", "false")
    monkeypatch.setenv("DELIVERY_SECRET_PROVIDER", "dev_env")
    with pytest.raises(ValueError, match="dev_env"):
        config._delivery("production")
    monkeypatch.setenv("DELIVERY_SECRET_PROVIDER", "disabled")
    assert config._delivery("production")["delivery_secret_provider"] == "disabled"


# ── GitHub adapter (recording transport; no network) ─────────────────────────


class Recorder:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append((method, url, headers, json.loads(body) if body else None))
        key = (method, url.removeprefix("https://api.github.com/repos/acme/svc"))
        status, payload = self.routes.get(key, (404, {"message": "Not Found"}))
        return status, {}, json.dumps(payload).encode()


def _gh(routes, token="secret-token-value"):
    rec = Recorder(routes)
    return GitHubProvider(token=token, transport=rec), rec


def test_github_commit_flow_and_fast_forward_only():
    routes = {
        ("GET", "/git/commits/base"): (200, {"sha": "base", "tree": {"sha": "t0"}, "parents": []}),
        ("POST", "/git/blobs"): (201, {"sha": "blob1"}),
        ("POST", "/git/trees"): (201, {"sha": "t1"}),
        ("POST", "/git/commits"): (201, {"sha": "c1"}),
        ("GET", "/branches/buildsphere%2Fx"): (200, {"name": "buildsphere/x", "commit": {"sha": "base"}}),
        ("GET", "/git/commits/c1"): (200, {"sha": "c1", "tree": {"sha": "t1"}, "parents": [{"sha": "base"}]}),
        ("PATCH", "/git/refs/heads/buildsphere/x"): (200, {"object": {"sha": "c1"}}),
    }
    gh, rec = _gh(routes)
    c = gh.create_commit(
        "acme", "svc", base_commit="base", message="m", changes=[FileChange("a.py", b"x\n"), FileChange("old.py", None)]
    )
    assert c.sha == "c1" and c.parents == ("base",)
    tree_call = next(x for x in rec.calls if x[1].endswith("/git/trees"))
    assert tree_call[3]["base_tree"] == "t0"  # unrelated files are preserved
    assert {"path": "old.py", "mode": "100644", "type": "blob", "sha": None} in tree_call[3]["tree"]
    gh.update_branch("acme", "svc", "buildsphere/x", "c1", expected_sha="base")
    patch = next(x for x in rec.calls if x[0] == "PATCH")
    assert patch[3] == {"sha": "c1", "force": False}
    assert all(x[2]["Authorization"] == "Bearer secret-token-value" for x in rec.calls)
    with pytest.raises(ProviderError) as exc:
        gh.update_branch("acme", "svc", "buildsphere/x", "c1", expected_sha="moved")
    assert exc.value.code == "STALE_BRANCH"


def test_github_refuses_non_fast_forward_and_unsafe_responses():
    routes = {
        ("GET", "/branches/b"): (200, {"name": "b", "commit": {"sha": "head"}}),
        ("GET", "/git/commits/c9"): (200, {"sha": "c9", "tree": {"sha": "t"}, "parents": [{"sha": "elsewhere"}]}),
        ("GET", ""): (301, {}),
        ("GET", "/git/commits/big"): (200, {"sha": "big", "tree": {"sha": "tt"}, "parents": []}),
        ("GET", "/git/trees/tt?recursive=1"): (200, {"truncated": True, "tree": []}),
    }
    gh, rec = _gh(routes)
    with pytest.raises(ProviderError) as exc:
        gh.update_branch("acme", "svc", "b", "c9", expected_sha="head")
    assert exc.value.code == "NOT_FAST_FORWARD"
    assert not any(x[0] == "PATCH" for x in rec.calls)
    with pytest.raises(ProviderError) as exc:
        gh.repository("acme", "svc")
    assert exc.value.code == "REDIRECT_REFUSED"
    with pytest.raises(ProviderError) as exc:
        gh.tree("acme", "svc", "big")
    assert exc.value.code == "TREE_TRUNCATED"


def test_github_without_credential_cannot_write_and_errors_hide_the_token():
    gh, rec = _gh({("GET", ""): (403, {"message": "bad credentials secret-token-value"})}, token=None)
    with pytest.raises(ProviderError) as exc:
        gh.create_branch("acme", "svc", "b", "sha")
    assert exc.value.code in ("CREDENTIAL_REQUIRED", "NOT_FOUND")
    with pytest.raises(ProviderError) as exc:
        gh._call("POST", "acme", "svc", "/git/refs", {"ref": "x"})
    assert exc.value.code == "CREDENTIAL_REQUIRED"
    tok, _ = _gh({("GET", ""): (403, {"message": "x"})})
    with pytest.raises(ProviderError) as exc:
        tok.repository("acme", "svc")
    assert "secret-token-value" not in exc.value.message and exc.value.code == "NOT_AUTHORIZED"
    with pytest.raises(ProviderError):
        tok._call("GET", "acme/../x", "svc", "")


# ── fakes ────────────────────────────────────────────────────────────────────


def test_fake_repository_is_fast_forward_only(sandbox_env):
    import uuid

    from src.delivery.fakes import FakeRepositoryProvider

    fake, name = FakeRepositoryProvider(), f"u-{uuid.uuid4().hex[:8]}"
    head = fake.seed("acme", name, {"a.py": b"1\n"})
    c = fake.create_commit("acme", name, base_commit=head, changes=[FileChange("a.py", b"2\n")], message="m")
    fake.create_branch("acme", name, "b", c.sha)
    other = fake.create_commit("acme", name, base_commit=head, changes=[FileChange("a.py", b"3\n")], message="n")
    with pytest.raises(ProviderError) as exc:
        fake.update_branch("acme", name, "b", other.sha, expected_sha=c.sha)
    assert exc.value.code == "NOT_FAST_FORWARD"
    assert fake.tree("acme", name, c.sha)["a.py"].sha == git_blob_sha(b"2\n")


def test_fake_deployments_are_idempotent_and_verify_artifacts(sandbox_env):
    from src.delivery.fakes import FakeDeploymentProvider

    p = FakeDeploymentProvider()
    t = {"id": "t-" + hashlib.sha256(b"x").hexdigest()[:8], "name": "fake-dev", "config": {}}
    art = b"artifact"
    a = p.submit(
        t, idempotency_key="k1", artifact=art, artifact_sha256=_sha(art), metadata={}, secrets={"S": "s3cr3t-value-xyz"}
    )
    assert p.submit(t, idempotency_key="k1", artifact=art, artifact_sha256=_sha(art), metadata={}, secrets={}) == a
    with pytest.raises(ProviderError):
        p.submit(t, idempotency_key="k2", artifact=art, artifact_sha256="0" * 64, metadata={}, secrets={})
    assert "s3cr3t-value-xyz" not in json.dumps(p.status(t, a).__dict__)


# ── build harness ────────────────────────────────────────────────────────────


def test_build_archive_is_deterministic_and_reverifiable():
    files = [("a.py", b"x = 1\n", False), ("b/c.txt", b"hi\n", True)]
    one, two = build.make_archive(files), build.make_archive(list(files))
    assert one == two
    assert build.read_archive(one) == {"a.py": b"x = 1\n", "b/c.txt": b"hi\n"}
    assert build.command() == build.command() and build.is_build_command(build.command())
    assert all(len(a) <= 1000 for a in build.command()) and len(build.command()) <= 64


def test_build_emulator_detects_compile_errors_without_running_code():
    out = build.fake_build_emulator(build.command(), {"ok.py": b"x = 1\n", "bad.py": b"def f(:\n"})
    rep = json.loads(out[3]["build/report.json"])
    assert rep["ok"] is False and rep["compile_errors"][0]["path"] == "bad.py"
    assert build.fake_build_emulator(["python", "-c", "print(1)"], {}) is None


def test_read_archive_refuses_unsafe_members():
    import gzip
    import io
    import tarfile

    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        info = tarfile.TarInfo("../escape")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ValueError):
        build.read_archive(gzip.compress(raw.getvalue()))
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as tar:
        link = tarfile.TarInfo("link")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    with pytest.raises(ValueError):
        build.read_archive(gzip.compress(raw.getvalue()))
    with pytest.raises(ValueError):
        build.read_archive(base64.b64encode(b"not an archive"))
