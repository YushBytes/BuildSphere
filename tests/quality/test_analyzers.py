"""
Deterministic units: secret detection and redaction, SAST rules, version ordering and advisory matching,
API contracts, migration graphs, architecture policies, accessibility, result parsing, gates, planning,
harness encoding and architectural guards. Nothing here executes project code.
"""

import ast
import base64
import json
import pathlib
import zlib

import pytest

from src.config import get_settings
from src.project_intel import inventory
from src.quality import (
    accessibility,
    api_contract,
    architecture_policy,
    gates,
    harness,
    migrations,
    planning,
    profiles,
    results,
    sast,
    secrets,
    versions,
    vulns,
)
from src.quality.source import SourceFile, SourceView
from src.workflows.quality import static_analysis

from .conftest import junit


def view(files: dict[str, str], excluded: tuple[str, ...] = ()) -> SourceView:
    out, texts = [], {}
    for path, text in sorted(files.items()):
        info = inventory.inspect(path, text.encode())
        status = info.excluded_reason or "stored"
        out.append(SourceFile(path, "0" * 64, len(text), info.language, info.category, status))
        if status == "stored":
            texts[path] = text
    for path in excluded:
        out.append(SourceFile(path, None, 10, "unknown", "configuration", "secret_excluded"))
    return SourceView("ws", "r" * 64, out, texts)


# ── secrets ──────────────────────────────────────────────────────────────────


def test_secrets_are_detected_with_location_and_never_stored():
    v = view(
        {
            "app/config.py": "x = 1\nAWS = 'AKIAABCDEFGHIJKLMNOP'\nTOKEN = 'ghp_" + "a" * 36 + "'\n",
            "app/db.py": "URL = 'postgresql://admin:s3cr3tpass@db:5432/x'\n",
            "app/ok.py": "password = 'changeme-example'\n",  # placeholder: not reported
            "tests/test_x.py": "key = 'AKIAZZZZZZZZZZZZZZZZ'\n",
        },
        excluded=(".env",),
    )
    findings, details = secrets.scan(v)
    by = {(f["path"], f["line_start"]): f for f in findings}
    assert by[("app/config.py", 2)]["evidence"]["detector"] == "aws_access_key_id"
    assert by[("app/config.py", 3)]["evidence"]["detector"] == "github_token"
    assert by[("app/db.py", 1)]["evidence"]["detector"] == "database_url_credentials"
    assert ("app/ok.py", 1) not in by
    assert by[("tests/test_x.py", 1)]["confidence"] == "medium"  # fixture path: lower confidence
    assert any(f["rule"] == "secret.secret_bearing_file" and f["path"] == ".env" for f in findings)
    dump = json.dumps(findings)
    for raw in ("AKIAABCDEFGHIJKLMNOP", "s3cr3tpass", "ghp_aaaa"):
        assert raw not in dump
    assert details["files_scanned"] == 4


def test_redaction_of_free_text():
    text = "error: auth failed for postgresql://u:hunter2pass@h/db with key AKIAABCDEFGHIJKLMNOP"
    out = secrets.redact(text)
    assert "hunter2pass" not in out and "AKIAABCDEFGHIJKLMNOP" not in out and "[redacted]" in out


def test_secret_fingerprints_do_not_depend_on_the_value():
    a = secrets.scan_text("a.py", "k = 'AKIAABCDEFGHIJKLMNOP'\n")[0]["fingerprint"]
    b = secrets.scan_text("a.py", "k = 'AKIAZZZZZZZZZZZZZZZZ'\n")[0]["fingerprint"]
    assert a == b


# ── SAST ─────────────────────────────────────────────────────────────────────

SAST_SRC = """import hashlib, pickle, random, tempfile, os, ssl, jwt
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)
def f(data, request):
    eval(data)
    pickle.loads(data)
    h = hashlib.md5(data)
    token = random.random()
    tempfile.mktemp()
    jwt.decode(data, options={"verify_signature": False})
    os.chmod("/tmp/x", 0o777)
    ctx = ssl._create_unverified_context()
    return open(f"/srv/{request.args['name']}")
def g(resp):
    resp.set_cookie("session", "v")
    app.run(debug=True)
"""


def test_sast_rules_with_accurate_lines_and_honest_classification():
    findings, details = sast.scan(view({"app/main.py": SAST_SRC}))
    lines = {f["rule"]: f["line_start"] for f in findings}
    assert lines["sast.cors_wildcard_credentials"] == 5
    assert lines["sast.dynamic_execution"] == 7
    assert lines["sast.unsafe_deserialization"] == 8
    assert lines["sast.weak_hash"] == 9
    assert lines["sast.insecure_random"] == 10
    assert lines["sast.insecure_temp_file"] == 11
    assert lines["sast.jwt_verification_disabled"] == 12
    assert lines["sast.dangerous_file_permissions"] == 13
    assert lines["sast.weak_tls_protocol"] == 14
    assert lines["sast.path_traversal_indicator"] == 15
    assert lines["sast.insecure_cookie"] == 17
    assert lines["sast.debug_enabled"] == 18
    kinds = {f["kind"] for f in findings}
    assert kinds <= {"static_indicator", "heuristic"}  # never presented as confirmed vulnerabilities
    assert all("not established" in f["description"] for f in findings)
    assert details["python"] == 1


def test_sast_safe_code_and_false_positive_controls():
    safe = "import hashlib\nh = hashlib.md5(b'x', usedforsecurity=False)\nimport secrets\nt = secrets.token_hex()\n"
    findings, _ = sast.scan(view({"app/ok.py": safe}))
    assert findings == []


def test_sast_javascript_and_config_heuristics():
    js = "el.innerHTML = userInput;\nconst t = token = Math.random();\nhttps.request({rejectUnauthorized: false});\n"
    findings, details = sast.scan(
        view({"web/app.js": js, "requirements.txt": "--index-url http://pypi.local/\nx==1\n"})
    )
    rules = {f["rule"]: f for f in findings}
    assert rules["sast.html_injection_sink"]["kind"] == "heuristic"
    assert rules["sast.tls_verification_disabled"]["line_start"] == 3
    assert rules["sast.insecure_package_index"]["path"] == "requirements.txt"


# ── versions and advisories ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("eco", "lo", "hi"),
    [
        ("PyPI", "1.0rc1", "1.0"),
        ("PyPI", "1.0", "1.0.post1"),
        ("PyPI", "1.0.dev1", "1.0a1"),
        ("PyPI", "1.9", "1.10"),
        ("npm", "1.0.0-alpha", "1.0.0"),
        ("npm", "1.0.0-alpha.1", "1.0.0-alpha.beta"),
        ("Go", "v1.2.3", "v1.10.0"),
        ("Maven", "2.9", "2.10.1"),
    ],
)
def test_version_ordering(eco, lo, hi):
    assert versions.key(eco, lo) < versions.key(eco, hi)


def test_unorderable_versions_are_unknown_not_guessed():
    entry = {"ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.0"}]}]}
    assert versions.affected("Maven", "1.0-SNAPSHOT", entry) is None
    assert versions.affected("PyPI", "not a version", entry) is None
    assert versions.affected("PyPI", "1.5", entry) is True and versions.affected("PyPI", "2.0", entry) is False


def _bundle(tmp_path, advisories, ecosystems=("PyPI", "npm", "crates.io", "Go")):
    p = tmp_path / "b.json"
    p.write_text(
        json.dumps(
            {
                "schema": vulns.BUNDLE_SCHEMA,
                "source": "synthetic",
                "version": "v1",
                "generated_at": "2026-12-01",
                "ecosystems": list(ecosystems),
                "advisories": advisories,
            }
        )
    )
    return vulns.load_bundle(str(p))


ADV = [
    {
        "id": "BSQ-SYNTH-1",
        "database_specific": {"severity": "CRITICAL"},
        "summary": "synthetic",
        "affected": [
            {
                "package": {"ecosystem": "PyPI", "name": "Django"},
                "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "4.0"}, {"fixed": "4.2.8"}]}],
            }
        ],
    },
    {
        "id": "BSQ-SYNTH-2",
        "affected": [
            {
                "package": {"ecosystem": "npm", "name": "minimist"},
                "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "1.2.6"}]}],
            }
        ],
    },
]


def test_vulnerable_unaffected_and_transitive_dependencies(tmp_path):
    lock = {
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"express": "^4"}},
            "node_modules/express": {"version": "4.18.0"},
            "node_modules/express/node_modules/minimist": {"version": "1.2.5"},
        },
    }
    v = view(
        {
            "requirements.txt": "django==4.1.0\nrequests==2.32.0\n",
            "package-lock.json": json.dumps(lock),
            "package.json": json.dumps({"dependencies": {"express": "^4"}}),
        }
    )
    status, reason, findings, details = vulns.scan(v, _bundle(tmp_path, ADV))
    vuln = [f for f in findings if f["rule"] == "dependency.known_vulnerability"]
    assert sorted(f["evidence"]["advisory_id"] for f in vuln) == ["BSQ-SYNTH-1", "BSQ-SYNTH-2"]
    django = next(f for f in vuln if f["evidence"]["package"] == "django")
    assert django["severity"] == "critical" and django["evidence"]["fixed_versions"] == ["4.2.8"]
    minimist = next(f for f in vuln if f["evidence"]["package"] == "minimist")
    assert minimist["evidence"]["direct"] is False  # transitive, from the lockfile
    assert "unrated" in minimist["description"]  # no severity in the advisory: labelled, not invented
    res = {r["name"]: r["result"] for r in details["results"]}
    assert res["requests"] == "no_known_vulnerabilities" and res["express"] == "no_known_vulnerabilities"
    assert status == "completed" and details["feed"]["version"] == "v1"


def test_missing_lockfile_and_ranges_are_unknown(tmp_path):
    v = view({"pyproject.toml": "[project]\nname='x'\ndependencies=['django>=4']\n"})
    status, reason, findings, details = vulns.scan(v, _bundle(tmp_path, ADV))
    assert status == "incomplete" and reason == "VERSIONS_UNKNOWN"
    assert details["results"][0]["result"] == "unknown"
    assert not [f for f in findings if f["rule"] == "dependency.known_vulnerability"]  # nothing fabricated


def test_unavailable_feed_is_scan_incomplete(tmp_path, monkeypatch):
    monkeypatch.setenv("QUALITY_ADVISORY_DB", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(vulns.FeedUnavailable):
            vulns.load_bundle()
    finally:
        get_settings.cache_clear()
    status, reason, findings, details = vulns.scan(view({"requirements.txt": "django==4.1.0\n"}), None)
    assert (status, reason) == ("incomplete", "SCAN_INCOMPLETE") and findings == []
    with pytest.raises(vulns.FeedUnavailable):
        vulns.load_bundle(str(tmp_path / "missing.json"))
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": "other"}))
    with pytest.raises(vulns.FeedUnavailable):
        vulns.load_bundle(str(bad))


def test_uncovered_ecosystem_and_unsupported_lockfile_are_unknown(tmp_path):
    v = view({"go.mod": "module x\n\nrequire (\n\tgithub.com/a/b v1.2.3\n)\n", "yarn.lock": "a@1:\n  version 1\n"})
    status, reason, _, details = vulns.scan(v, _bundle(tmp_path, ADV, ecosystems=("PyPI",)))
    assert status == "incomplete"
    assert details["results"][0]["reason"].startswith("ecosystem Go not covered")
    assert details["unsupported_lockfiles"][0]["path"] == "yarn.lock"


def test_cvss_base_scores():
    assert vulns.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H") == 9.8
    assert vulns.cvss3_base_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H") == 10.0
    assert vulns.cvss3_base_score("CVSS:3.1/AV:L/AC:H/PR:H/UI:R/S:U/C:L/I:N/A:N") == 1.8
    assert vulns.cvss3_base_score("CVSS:4.0/AV:N") is None


# ── API contract ─────────────────────────────────────────────────────────────


def test_api_duplicates_openapi_validation_and_baseline_compatibility():
    code = (
        "from fastapi import FastAPI\napp = FastAPI()\n\n@app.get('/items/{id}')\ndef a(id: int):\n    return 1\n\n"
        "@app.get('/items/{item_id}')\ndef b(item_id: int):\n    return 2\n\n@app.post('/orders')\ndef c():\n"
        "    return 3\n"
    )
    spec = {
        "openapi": "3.0.0",
        "paths": {
            "/items/{id}": {
                "get": {"operationId": "x", "responses": {"200": {"$ref": "#/components/responses/Missing"}}}
            },
            "/legacy": {"get": {"operationId": "x"}},
        },
    }
    v = view({"app/main.py": code, "openapi.json": json.dumps(spec)})
    res = api_contract.scan(
        v,
        static_analysis(v),
        {
            "run_id": "base",
            "routes": [{"method": "DELETE", "normalized": "/orders/{}"}, {"method": "GET", "normalized": "/items/{}"}],
        },
    )
    rules = sorted(f["rule"] for f in res["findings"])
    assert "api.duplicate_route" in rules and "api.openapi_unresolved_ref" in rules
    assert "api.openapi_duplicate_operation_id" in rules and "api.openapi_missing_responses" in rules
    assert "api.undocumented_route" in rules and "api.unimplemented_operation" in rules
    assert "api.breaking_route_removed" in rules
    dup = next(f for f in res["findings"] if f["rule"] == "api.duplicate_route")
    assert dup["line_start"] == 9 and dup["kind"] == "policy_violation"  # the handler's def line
    assert res["details"]["source"].startswith("static analysis")


def test_api_not_applicable_and_yaml_listed():
    assert api_contract.scan(view({"lib.py": "x = 1\n"}), [], None)["status"] == "not_applicable"
    res = api_contract.scan(view({"openapi.yaml": "openapi: 3.0.0\n"}), [], None)
    assert res["status"] == "completed" and res["details"]["unsupported_documents"] == ["openapi.yaml"]


# ── migrations ───────────────────────────────────────────────────────────────


def _mig(rev, down):
    down_src = repr(down)
    return f"revision = {rev!r}\ndown_revision = {down_src}\n"


def test_migration_graph_consistency():
    ok = migrations.scan(
        view(
            {
                "alembic.ini": "[alembic]\n",
                "m/a.py": _mig("a", None),
                "m/b.py": _mig("b", "a"),
                "m/c.py": _mig("c", "b"),
                "m/d.py": _mig("d", "b"),
                "m/e.py": _mig("e", ("c", "d")),
            }
        )
    )
    assert ok["status"] == "completed" and ok["findings"] == []  # merge revision resolves both heads
    assert ok["details"]["frameworks"]["alembic"]["heads"] == ["e"] and ok["details"]["runtime_supported"]
    bad = migrations.scan(
        view(
            {
                "m/a.py": _mig("a", None),
                "m/b.py": _mig("b", "a"),
                "m/c.py": _mig("c", "a"),
                "m/x.py": _mig("x", "zzz"),
                "m/y.py": _mig("y", None),
            }
        )
    )
    rules = sorted(f["rule"] for f in bad["findings"])
    assert "migrations.multiple_heads" in rules and "migrations.missing_parent" in rules
    assert "migrations.multiple_roots" in rules
    missing = next(f for f in bad["findings"] if f["rule"] == "migrations.missing_parent")
    assert missing["path"] == "m/x.py" and missing["line_start"] == 1


def test_migration_cycles_django_conflicts_and_unsupported():
    cyc = migrations.scan(view({"m/a.py": _mig("a", "b"), "m/b.py": _mig("b", "a")}))
    assert any(f["rule"] == "migrations.cycle" for f in cyc["findings"])
    dj = migrations.scan(
        view(
            {
                "shop/migrations/0001_initial.py": "class Migration:\n    dependencies = []\n",
                "shop/migrations/0002_a.py": "class Migration:\n    dependencies = [('shop', '0001_initial')]\n",
                "shop/migrations/0002_b.py": "class Migration:\n    dependencies = [('shop', '0001_initial')]\n",
            }
        )
    )
    assert [f["rule"] for f in dj["findings"]] == ["migrations.multiple_heads"]
    none = migrations.scan(view({"prisma/migrations/1/migration.sql": "create table x(id int);\n"}))
    assert none["status"] == "not_supported"
    assert migrations.scan(view({"app.py": "x=1\n"}))["status"] == "not_applicable"


# ── architecture ─────────────────────────────────────────────────────────────

ARCH = {
    "src/api/routes.py": "from src.domain import model\n",
    "src/domain/model.py": "from src.api import routes\nimport requests\n",
    "src/domain/__init__.py": "",
    "src/api/__init__.py": "",
    "src/infra/run.py": "import subprocess\ndef go():\n    subprocess.run(['ls'])\n",
}


def test_architecture_policy_violations_with_evidence():
    v = view(ARCH)
    policy = {
        "schema": "buildsphere.architecture-policy/1",
        "version": "7",
        "layers": [{"name": "api", "paths": ["src/api/**"]}, {"name": "domain", "paths": ["src/domain/**"]}],
        "rules": [
            {"id": "layering", "type": "layers"},
            {"id": "no-cycles", "type": "no_cycles"},
            {"id": "domain-no-http", "type": "forbidden_import", "source": ["src/domain/**"], "modules": ["requests"]},
            {
                "id": "no-host-exec",
                "type": "forbidden_call",
                "modules": ["subprocess.*"],
                "level": "error",
                "severity": "critical",
            },
            {"id": "deps", "type": "allowed_external", "modules": ["fastapi"], "level": "warning"},
        ],
    }
    res = architecture_policy.scan(v, static_analysis(v), policy)
    assert res["status"] == "completed" and res["details"]["policy_version"] == "7"
    by = {f["evidence"]["policy_rule"]: f for f in res["findings"]}
    assert by["layering"]["path"] == "src/domain/model.py" and by["layering"]["line_start"] == 1
    assert by["no-cycles"]["kind"] == "policy_violation"
    assert by["domain-no-http"]["line_start"] == 2
    assert by["no-host-exec"]["severity"] == "critical" and by["no-host-exec"]["line_start"] == 3
    assert by["deps"]["kind"] == "recommendation"


def test_default_policy_only_recommends_and_invalid_policy_is_an_error():
    v = view(ARCH)
    res = architecture_policy.scan(v, static_analysis(v), None)
    assert res["details"]["policy_source"].startswith("default")
    assert {f["kind"] for f in res["findings"]} == {"recommendation"}
    bad = architecture_policy.scan(
        v,
        static_analysis(v),
        {"schema": "buildsphere.architecture-policy/1", "version": "1", "rules": [{"id": "x", "type": "nope"}]},
    )
    assert bad["status"] == "error" and bad["reason_code"] == "POLICY_INVALID"
    repo = view(
        {
            **ARCH,
            ".buildsphere/architecture-policy.json": json.dumps(
                {"schema": "buildsphere.architecture-policy/1", "version": "repo-1", "rules": []}
            ),
        }
    )
    assert architecture_policy.scan(repo, static_analysis(repo), None)["details"]["policy_version"] == "repo-1"


# ── accessibility ────────────────────────────────────────────────────────────


def test_accessibility_static_checks():
    html = (
        "<html><body><h1>T</h1><h3>skip</h3><img src='a'><input id='q'><label for='n'>N</label>"
        "<input id='n'><button></button><a href='/'>home</a></body></html>"
    )
    res = accessibility.scan(view({"web/index.html": html, "web/App.tsx": "<img src={x} />\n"}))
    rules = sorted(f["rule"] for f in res["findings"])
    assert rules.count("a11y.img_missing_alt") == 2 and "a11y.heading_level_skipped" in rules
    assert "a11y.control_missing_label" in rules and "a11y.button_missing_name" in rules
    assert "a11y.html_missing_lang" in rules and "a11y.document_missing_title" in rules
    assert res["details"]["compliance_claim"] is None
    assert accessibility.scan(view({"a.py": "x=1\n"}))["status"] == "not_applicable"


# ── result parsing ───────────────────────────────────────────────────────────

OK_JOB = {"status": "completed", "failure_code": None, "exit_code": 0}


def _files(report, **extra):
    return {"quality/report.json": json.dumps(report).encode(), **extra}


def test_junit_parsing_counts_failures_skips_and_collection_errors():
    raw = junit(
        [("a", "t1", "passed"), ("a", "t2", "failed"), ("a", "t3", "skipped"), ("", "tests/x.py", "collection")]
    )
    res = results.tests(
        OK_JOB,
        _files({"status": "ran", "exit_code": 2, "junit": "junit.xml"}, **{"quality/junit.xml": raw}),
        {"framework": "pytest"},
        set(),
    )
    assert res["status"] == "failed"
    assert (
        res["metrics"]["passed"],
        res["metrics"]["failed"],
        res["metrics"]["skipped"],
        res["metrics"]["collection_errors"],
    ) == (1, 1, 1, 1)


def test_malformed_and_inconsistent_reports_never_pass():
    malformed = results.tests(
        OK_JOB,
        _files({"status": "ran", "exit_code": 0, "junit": "junit.xml"}, **{"quality/junit.xml": b"<testsuites><oops"}),
        {"framework": "pytest"},
        set(),
    )
    assert malformed["status"] == "error" and malformed["reason_code"] == "REPORT_UNPARSEABLE"
    xxe = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><testsuite/>'
    assert (
        results.tests(
            OK_JOB,
            _files({"status": "ran", "exit_code": 0, "junit": "junit.xml"}, **{"quality/junit.xml": xxe}),
            {"framework": "pytest"},
            set(),
        )["status"]
        == "error"
    )
    inconsistent = results.tests(
        OK_JOB,
        _files(
            {"status": "ran", "exit_code": 1, "junit": "junit.xml"},
            **{"quality/junit.xml": junit([("a", "t", "passed")])},
        ),
        {"framework": "pytest"},
        set(),
    )
    assert inconsistent["status"] == "error" and inconsistent["reason_code"] == "REPORT_INCONSISTENT"
    nothing = results.tests(OK_JOB, _files({"status": "ran", "exit_code": 5}), {"framework": "pytest"}, set())
    assert nothing["status"] == "incomplete" and nothing["reason_code"] == "NO_TESTS_COLLECTED"
    skipped = results.tests(
        OK_JOB,
        _files(
            {"status": "ran", "exit_code": 0, "junit": "junit.xml"},
            **{"quality/junit.xml": junit([("a", "t", "skipped")])},
        ),
        {"framework": "pytest"},
        set(),
    )
    assert skipped["status"] == "incomplete"
    assert results.tests(OK_JOB, {}, {"framework": "pytest"}, set())["reason_code"] == "REPORT_MISSING"
    assert (
        results.tests(OK_JOB, {"quality/report.json": b"{"}, {"framework": "pytest"}, set())["reason_code"]
        == "REPORT_UNPARSEABLE"
    )


def test_environment_failures_are_distinguished_from_test_failures():
    report = {
        "status": "ran",
        "tool": {"name": "unittest"},
        "cases": [
            {
                "id": "unittest.loader._FailedTest.test_app",
                "outcome": "error",
                "message": "ImportError: Failed to import test module\nModuleNotFoundError: No module named 'requests'",
            }
        ],
        "loader_errors": [],
    }
    res = results.tests(OK_JOB, _files(report), {"framework": "unittest"}, {"requests"})
    assert res["status"] == "error" and res["reason_code"] == "DEPENDENCIES_UNAVAILABLE"
    own = results.tests(
        OK_JOB,
        _files({**report, "cases": [{**report["cases"][0], "message": "No module named 'app'"}]}),
        {"framework": "unittest"},
        {"requests"},
    )
    assert own["status"] == "failed"  # a project module missing is a real collection error


@pytest.mark.parametrize(
    ("job", "status", "code"),
    [
        ({"status": "expired", "failure_code": "DEADLINE_EXCEEDED"}, "timed_out", "DEADLINE_EXCEEDED"),
        ({"status": "cancelled", "failure_code": "CANCELLED"}, "cancelled", "CANCELLED"),
        ({"status": "failed", "failure_code": "RUNTIME_PROFILE_UNAVAILABLE"}, "blocked", "RUNTIME_PROFILE_UNAVAILABLE"),
        ({"status": "failed", "failure_code": "MEMORY_LIMIT_EXCEEDED"}, "error", "MEMORY_LIMIT_EXCEEDED"),
        ({"status": "failed", "failure_code": "UNSAFE_OUTPUT_SYMLINK"}, "error", "UNSAFE_OUTPUT_SYMLINK"),
    ],
)
def test_sandbox_outcomes_map_to_honest_statuses(job, status, code):
    res = results.build(job, {}, {})
    assert (res["status"], res["reason_code"]) == (status, code)


def test_build_lint_format_and_typecheck_parsing():
    built = results.build(
        OK_JOB,
        _files(
            {
                "status": "ran",
                "verdict": "failed",
                "files": 2,
                "errors": [{"path": "a.py", "line": 3, "message": "invalid syntax"}],
            }
        ),
        {},
    )
    assert built["status"] == "failed" and built["findings"][0]["line_start"] == 3
    partial = results.build(
        OK_JOB,
        _files({"status": "ran", "verdict": "passed", "files": 2, "errors": []}),
        {"unverified_ecosystems": ["javascript"]},
    )
    assert partial["status"] == "incomplete" and partial["reason_code"] == "PARTIAL_COVERAGE"
    lint = results.lint(
        OK_JOB,
        _files(
            {
                "status": "ran",
                "exit_code": 1,
                "cwd": "/workspace/work",
                "report": [
                    {
                        "code": "F401",
                        "message": "unused",
                        "filename": "/workspace/work/app/a.py",
                        "location": {"row": 4, "column": 1},
                    }
                ],
            }
        ),
    )
    assert lint["status"] == "failed" and lint["findings"][0]["path"] == "app/a.py"
    cfg_error = results.lint(OK_JOB, _files({"status": "ran", "exit_code": 2, "report": None}))
    assert cfg_error["status"] == "error"
    fmt = results.format_check(OK_JOB, _files({"status": "ran", "exit_code": 1, "output_tail": "Would reformat: a.py"}))
    assert fmt["status"] == "failed" and fmt["findings"][0]["path"] == "a.py"
    mypy = results.typecheck(
        OK_JOB,
        _files(
            {
                "status": "ran",
                "exit_code": 1,
                "output_tail": "app/a.py:3:5: error: Incompatible types  [assignment]\n"
                "app/b.py:1: error: Cannot find implementation or library stub for "
                'module named "requests"  [import-not-found]\n',
            }
        ),
        {"requests"},
    )
    assert mypy["status"] == "failed" and mypy["metrics"] == {
        "errors": 1,
        "missing_third_party_stubs": 1,
        "duration_ms": None,
    }
    only_env = results.typecheck(
        OK_JOB,
        _files(
            {
                "status": "ran",
                "exit_code": 1,
                "output_tail": "a.py:1: error: Cannot find implementation or library stub for "
                'module named "requests"  [import-not-found]\n',
            }
        ),
        {"requests"},
    )
    assert only_env["status"] == "error" and only_env["reason_code"] == "DEPENDENCIES_UNAVAILABLE"


def test_logs_are_bounded_and_redacted_in_findings():
    msg = "x" * 10_000 + " AKIAABCDEFGHIJKLMNOP"
    report = {"status": "ran", "cases": [{"id": "t", "outcome": "failed", "message": msg}], "loader_errors": []}
    res = results.tests(OK_JOB, _files(report), {"framework": "unittest"}, set())
    assert len(res["findings"][0]["description"]) <= 2000
    assert "AKIA" not in json.dumps(res)


def test_migration_runtime_requires_a_disposable_database():
    rep = {
        "status": "ran",
        "database": {"engine": "sqlite", "version": "3", "disposable": False},
        "steps": [{"step": "upgrade_head", "ok": True}],
    }
    assert results.migrations_runtime(OK_JOB, _files(rep))["reason_code"] == "DATABASE_NOT_DISPOSABLE"
    rep["database"]["disposable"] = True
    rep["steps"] = [{"step": "upgrade_head", "ok": True}, {"step": "downgrade_base", "ok": False, "error": "boom"}]
    assert results.migrations_runtime(OK_JOB, _files(rep))["status"] == "failed"
    rep["steps"] = [{"step": "upgrade_head", "ok": True}]
    rep["drift"] = {"status": "drift", "detail": "New upcoming operations detected"}
    assert results.migrations_runtime(OK_JOB, _files(rep))["findings"][0]["rule"] == "migrations.drift"
    rep["drift"] = {"status": "check_error", "detail": "no MetaData"}
    checked = results.migrations_runtime(OK_JOB, _files(rep))
    assert checked["status"] == "passed" and "could not be checked" in checked["summary"]


# ── gates ────────────────────────────────────────────────────────────────────


def _profile(pid="standard"):
    return profiles.resolve(profiles.get_profile(pid, 1), None)


def _all(status="passed", **overrides):
    out = []
    for c in profiles.profile_checks(_profile()):
        default = "completed" if not profiles.CHECKS[c].executes_code else status
        out.append({"check_id": c, "status": overrides.get(c, default), "reason_code": None})
    return out


def _f(category="security", severity="critical", confidence="high", kind="static_indicator", state="new"):
    return {
        "id": "f",
        "fingerprint": "fp",
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "kind": kind,
        "state": state,
        "rule": "r",
    }


def test_gate_outcomes():
    p = _profile()
    assert gates.evaluate(p, _all(), [])["outcome"] == "PASS"
    assert gates.evaluate(p, _all(), [_f()])["outcome"] == "FAIL"  # critical security finding blocks
    assert gates.evaluate(p, _all(), [_f(severity="high")])["outcome"] == "PASS"  # below the Standard threshold
    assert gates.evaluate(p, _all(), [_f(state="accepted_risk")])["outcome"] == "PASS"
    assert gates.evaluate(p, _all(), [_f(kind="recommendation")])["outcome"] == "PASS"
    assert gates.evaluate(p, _all(tests="failed"), [])["outcome"] == "FAIL"
    assert gates.evaluate(p, _all(typecheck="not_supported"), [])["outcome"] == "INCOMPLETE"
    assert gates.evaluate(p, _all(build="blocked"), [])["outcome"] == "BLOCKED"
    assert gates.evaluate(p, _all(build="blocked", tests="failed"), [])["outcome"] == "FAIL"
    missing = [c for c in _all() if c["check_id"] != "secrets"]
    decided = gates.evaluate(p, missing, [])
    assert decided["outcome"] == "INCOMPLETE" and "secrets" in decided["checks_without_evidence"]
    na = [{**c, "status": "not_applicable"} for c in _all()]
    assert gates.evaluate(p, na, [])["outcome"] == "NOT_APPLICABLE"
    assert gates.evaluate(p, [], [], blocked_reason="X")["outcome"] == "BLOCKED"


def test_score_never_hides_a_failure():
    p = _profile()
    d = gates.evaluate(p, _all(tests="failed"), [])
    assert d["outcome"] == "FAIL" and d["score"]["value"] > 80 and d["score"]["authoritative"] is False


def test_waiver_policy():
    p = _profile()
    assert gates.can_waive(p, {"severity": "critical"}, "accepted_risk")
    assert gates.can_waive(p, {"severity": "critical"}, "suppressed") is None
    assert gates.can_waive(p, {"severity": "high"}, "accepted_risk") is None
    assert gates.can_waive(_profile("comprehensive"), {"severity": "high"}, "accepted_risk")


def test_profile_overrides_are_explicit():
    r = profiles.resolve(profiles.get_profile("quick", 1), {"require": ["tests"], "limits": {"memory_mib": 512}})
    assert "tests" in profiles.required_checks(r) and r["limits"]["memory_mib"] == 512 and r["override_applied"]
    with pytest.raises(ValueError):
        profiles.resolve(profiles.get_profile("quick", 1), {"require": ["nope"]})
    with pytest.raises(profiles.UnknownProfile):
        profiles.get_profile("standard", 99)


# ── planning and harnesses ───────────────────────────────────────────────────


def test_planning_detects_frameworks_and_reports_unsupported(sandbox_env):
    sandbox_env(SANDBOX_BACKEND="fake")
    ws = {"id": "w", "revision_sha256": "r" * 64}
    py = view({"app/a.py": "x=1\n", "tests/test_a.py": "import unittest\n"})
    plan = planning.plan(py, _profile(), ws, True)
    assert plan["checks"]["tests"]["framework"] == "unittest" and plan["checks"]["tests"]["status"] == "planned"
    assert {e["check_id"] for e in plan["executions"]} == {"build", "tests", "lint", "format", "typecheck"}
    assert len(plan["plan_sha256"]) == 64
    pyt = view({"app/a.py": "x=1\n", "tests/test_a.py": "import pytest\n"})
    assert planning.plan(pyt, _profile(), ws, True)["checks"]["tests"]["framework"] == "pytest"
    no_tests = planning.plan(view({"app/a.py": "x=1\n"}), _profile(), ws, True)
    assert no_tests["checks"]["tests"]["status"] == "incomplete"
    js = planning.plan(view({"package.json": "{}", "index.js": "x\n"}), _profile(), ws, True)
    assert js["checks"]["build"]["status"] == "not_supported" and js["executions"] == []
    off = planning.plan(py, _profile(), ws, False)
    assert off["checks"]["build"]["status"] == "blocked" and off["executions"] == []
    sandbox_env(QUALITY_BASE_IMAGE="nope", QUALITY_TOOL_IMAGE="nope")
    assert planning.plan(py, _profile(), ws, True)["checks"]["build"]["reason_code"] == "IMAGE_NOT_CONFIGURED"


def test_plan_hash_binds_every_request(sandbox_env):
    sandbox_env(SANDBOX_BACKEND="fake")
    plan = planning.plan(view({"app/a.py": "x=1\n"}), _profile(), {"id": "w", "revision_sha256": "r" * 64}, True)
    tampered = json.loads(json.dumps(plan))
    tampered["executions"][0]["request"]["limits"]["memory_mib"] = 16384
    assert planning.plan_hash(tampered) != plan["plan_sha256"]


def test_harness_commands_fit_the_contract_and_decode_to_the_reviewed_source():
    from src.boom.sandbox_contract import SandboxJobSpec

    for h in harness.HARNESSES.values():
        cmd = h.command({"timeout": 60, "mode": "lint", "targets": ["."]})
        assert all(len(a) <= 1000 for a in cmd) and len(cmd) <= 64
        assert harness.parse_label(cmd)[0] == h.label
        decoded = zlib.decompress(base64.b64decode("".join(cmd[6:]))).decode()
        assert decoded == h.program  # the approved bytes are exactly the reviewed program
        ast.parse(decoded)  # parsed (never executed) to prove it is valid Python
        SandboxJobSpec.model_fields["command"]  # noqa: B018 — the contract field exists


# ── architectural guards ─────────────────────────────────────────────────────


def test_quality_guardian_never_starts_processes_or_opens_network_connections():
    forbidden = {"subprocess", "socket", "urllib.request", "http.client", "requests", "httpx", "os.system"}
    for path in pathlib.Path("src/quality").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name for a in node.names} & forbidden, path
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "") not in forbidden, path
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("system", "popen", "exec_command"), path
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("eval", "exec"), path
    for module in ("src/workflows/quality.py", "src/workflows/quality_api.py", "src/workflows/quality_tools.py"):
        text = pathlib.Path(module).read_text(encoding="utf-8")
        assert "subprocess" not in text and "os.system" not in text


def test_execution_checks_only_reach_project_code_through_the_sandbox():
    text = pathlib.Path("src/workflows/quality.py").read_text(encoding="utf-8")
    assert "create_execution(" in text  # Assembly Sandbox jobs (sandbox_execution@1) are the only path
    for name in ("backend.run", "DockerBackend", "FakeBackend", "get_backend().run"):
        assert name not in text
