"""
Deterministic Recovery Engine units: patch building/validation/application, the in-sandbox harness (encoding and
algorithm parity), risk policy, classification, diagnosis separation, comparison with line mapping, outcomes,
the state machine, policies, Quality Guardian delegation and architectural guards.
"""

import ast
import base64
import hashlib
import json
import pathlib
import zlib

import pytest

from src.boom.sandbox_contract import SandboxJobSpec  # noqa: F401 — the command fits the job contract (below)
from src.recovery import classify, compare, diagnosis, harness, patches, repairs, risk
from src.recovery import policy as rpolicy
from src.recovery.contracts import TRANSITIONS, IllegalTransition, check_transition
from src.sandbox.workspace import revision_hash

LIMITS = patches.Limits(5, 64 * 1024, 200)
BASE = {"app/a.py": b"import os\nimport sys\n\n\ndef f():\n    return sys.argv\n", "README.md": b"# x\n"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def manifest() -> dict[str, str]:
    return {p: sha(d) for p, d in BASE.items()}


def build(edits, limits=LIMITS, base=None):
    base = base or BASE
    return patches.build({p: sha(d) for p, d in base.items()}, lambda p: base[p], "r" * 64, edits, limits)


EDIT = {"path": "app/a.py", "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": []}], "reason": "x"}


# ── patches ──────────────────────────────────────────────────────────────────


def test_build_apply_and_predict_the_repaired_revision():
    built = build([EDIT])
    f = built["patch"]["files"][0]
    assert f["base_sha256"] == sha(BASE["app/a.py"]) and f["op"] == "modify"
    out = patches.apply_files(BASE, built["patch"])
    assert out["app/a.py"] == b"import sys\n\n\ndef f():\n    return sys.argv\n"
    expected = revision_hash(sorted({**manifest(), "app/a.py": sha(out["app/a.py"])}.items()))
    assert built["expected_revision_sha256"] == expected


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("../etc/passwd", "UNSAFE_PATH"),
        ("/etc/passwd", "ABSOLUTE_PATH"),
        ("C:/x.py", "ABSOLUTE_PATH"),
        ("a/./b.py", "UNSAFE_PATH"),
        ("a\\b.py", "UNSAFE_PATH"),
        (".git/config", "FORBIDDEN_PATH"),
        (".env", "FORBIDDEN_PATH"),
        ("keys/server.pem", "FORBIDDEN_PATH"),
    ],
)
def test_unsafe_paths_are_rejected(path, code):
    with pytest.raises(patches.PatchError) as exc:
        build([{**EDIT, "path": path, "op": "create", "content": "x\n"}])
    assert exc.value.code == code


def test_stale_overlapping_and_invalid_hunks_are_rejected():
    stale = {**EDIT, "hunks": [{"start_line": 1, "old_lines": ["import json"], "new_lines": []}]}
    with pytest.raises(patches.PatchError, match="lines at 1") as e1:
        build([stale])
    assert e1.value.code == "STALE_BASE"
    with pytest.raises(patches.PatchError) as e2:
        build([{**EDIT, "base_sha256": "0" * 64}])
    assert e2.value.code == "STALE_BASE"
    overlap = {
        **EDIT,
        "hunks": [
            {"start_line": 1, "old_lines": ["import os", "import sys"], "new_lines": []},
            {"start_line": 2, "old_lines": ["import sys"], "new_lines": ["import json"]},
        ],
    }
    with pytest.raises(patches.PatchError) as e3:
        build([overlap])
    assert e3.value.code == "OVERLAPPING_HUNKS"
    with pytest.raises(patches.PatchError) as e4:
        build([EDIT, EDIT])
    assert e4.value.code == "DUPLICATE_FILE"
    with pytest.raises(patches.PatchError) as e5:
        build([{**EDIT, "hunks": [{"start_line": 99, "old_lines": ["x"], "new_lines": []}]}])
    assert e5.value.code == "HUNK_OUT_OF_RANGE"
    with pytest.raises(patches.PatchError) as e6:
        build([{**EDIT, "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": ["a\nb"]}]}])
    assert e6.value.code == "INVALID_HUNK"


def test_limits_binary_and_existence_rules():
    with pytest.raises(patches.PatchError) as e1:
        build([EDIT], patches.Limits(5, 64 * 1024, 0))
    assert e1.value.code == "PATCH_TOO_LARGE"
    many = [{"path": f"n{i}.py", "op": "create", "content": "x\n"} for i in range(6)]
    with pytest.raises(patches.PatchError) as e2:
        build(many)
    assert e2.value.code == "TOO_MANY_FILES"
    with pytest.raises(patches.PatchError) as e3:
        build([{"path": "app/a.py", "op": "create", "content": "x"}])
    assert e3.value.code == "FILE_EXISTS"
    with pytest.raises(patches.PatchError) as e4:
        build([{"path": "app/a.py/x.py", "op": "create", "content": "x"}])
    assert e4.value.code == "PATH_CONFLICT"
    binary = {**BASE, "img.bin": b"\x00\x01"}
    with pytest.raises(patches.PatchError) as e5:
        build([{"path": "img.bin", "hunks": [{"start_line": 1, "old_lines": ["x"], "new_lines": []}]}], base=binary)
    assert e5.value.code == "BINARY_NOT_SUPPORTED"
    with pytest.raises(patches.PatchError) as e6:
        build([{"path": "nope.py", "hunks": [{"start_line": 1, "old_lines": [], "new_lines": ["x"]}]}])
    assert e6.value.code == "FILE_NOT_FOUND"
    with pytest.raises(patches.PatchError) as e7:
        build([])
    assert e7.value.code == "EMPTY_PATCH"


def test_a_patch_never_applies_to_another_revision():
    built = build([EDIT])
    other = {**BASE, "app/a.py": b"import os\n# changed\n"}
    with pytest.raises(patches.PatchError) as exc:
        patches.apply_files(other, built["patch"])
    assert exc.value.code == "STALE_BASE"


def test_crlf_and_trailing_newline_are_preserved():
    crlf = {"w.py": b"a\r\nb\r\nc\r\n"}
    built = build([{"path": "w.py", "hunks": [{"start_line": 2, "old_lines": ["b"], "new_lines": ["B"]}]}], base=crlf)
    assert patches.apply_files(crlf, built["patch"])["w.py"] == b"a\r\nB\r\nc\r\n"
    noeol = {"w.py": b"a\nb"}
    built = build([{"path": "w.py", "hunks": [{"start_line": 2, "old_lines": ["b"], "new_lines": ["c"]}]}], base=noeol)
    assert patches.apply_files(noeol, built["patch"])["w.py"] == b"a\nc"


def test_line_mapping():
    built = build(
        [
            {
                "path": "app/a.py",
                "hunks": [
                    {"start_line": 1, "old_lines": ["import os"], "new_lines": []},
                    {"start_line": 5, "old_lines": ["def f():"], "new_lines": ["def f():  # x", "    pass"]},
                ],
            }
        ]
    )
    maps = patches.line_map(built["patch"])
    assert patches.map_line(maps, "app/a.py", 2) == 1
    assert patches.map_line(maps, "app/a.py", 1) is None
    assert patches.map_line(maps, "app/a.py", 6) == 6  # -1 + 1
    assert patches.map_line(maps, "README.md", 1) == "unchanged"


# ── the in-sandbox harness ───────────────────────────────────────────────────


def test_harness_command_fits_the_job_contract_and_embeds_the_exact_patch():
    built = build([EDIT])
    cmd = harness.command(built["patch"])
    assert all(len(a) <= 1000 for a in cmd) and len(cmd) <= 64 and cmd[4] == harness.LABEL
    assert harness.patch_from_command(cmd) == json.loads(json.dumps(built["patch"], sort_keys=True))
    program = zlib.decompress(base64.b64decode("".join(cmd[6:]))).decode()
    ast.parse(program)  # parsed, never executed
    assert program.endswith(harness._PROGRAM) and harness.TEMPLATE_SHA256 == sha(harness._PROGRAM.encode())
    assert harness.command_sha256(built["patch"]) == harness.command_sha256(built["patch"])  # deterministic
    tampered = cmd[:6] + [base64.b64encode(zlib.compress(program.replace("ROOT", "R00T").encode())).decode()]
    assert harness.patch_from_command(tampered) is None


def test_harness_algorithm_matches_the_control_plane():
    """The harness's apply_hunks (BuildSphere code, loaded here only for this parity check) equals patches'."""
    tree = ast.parse(harness._PROGRAM)
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("split", "join", "apply_hunks")]
    namespace: dict = {}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "harness", "exec"), namespace)  # noqa: S102
    cases = [
        ("a\nb\nc\n", [{"start_line": 2, "old_lines": ["b"], "new_lines": ["x", "y"]}]),
        ("a\r\nb\r\n", [{"start_line": 1, "old_lines": ["a"], "new_lines": []}]),
        ("", [{"start_line": 1, "old_lines": [], "new_lines": ["new"]}]),
        ("a\nb", [{"start_line": 3, "old_lines": [], "new_lines": ["c"]}]),
    ]
    for text, hunks in cases:
        assert namespace["apply_hunks"](text, hunks) == patches.apply_hunks(text, hunks, "t")


# ── deterministic repairs ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("line", "message", "expected"),
    [
        ("import os", "`os` imported but unused", []),
        ("import os, sys", "`os` imported but unused", ["import sys"]),
        ("from typing import Any, List", "`typing.List` imported but unused", ["from typing import Any"]),
        ("    from x import y as z  # c", "`x.y` imported but unused", []),
    ],
)
def test_unused_import_fixes(line, message, expected):
    f = {
        "id": "f",
        "path": "m.py",
        "line_start": 1,
        "title": f"F401: {message}",
        "description": message,
        "rule": "ruff.F401",
    }
    edits = repairs.unused_import(f, line + "\n")
    assert edits[0]["hunks"][0]["new_lines"] == expected


def test_no_deterministic_fix_when_unsure():
    f = {"id": "f", "path": "m.py", "line_start": 1, "title": "F401: `os` imported but unused", "rule": "ruff.F401"}
    assert repairs.unused_import(f, "from x import (\n  os,\n)\n") is None
    assert repairs.generate([{**f, "rule": "ruff.E501"}], lambda p: "") is None


# ── risk ─────────────────────────────────────────────────────────────────────


def _risk(edits, category="TEST_FAILURE", base=None):
    base = base or BASE
    built = build(edits, base=base)
    return risk.evaluate(built["patch"], category, {p: d.decode() for p, d in base.items()})


def test_risk_levels():
    assert _risk([EDIT], "LINT_ERROR")["risk"] == "LOW"
    logic = {
        "path": "app/a.py",
        "hunks": [{"start_line": 6, "old_lines": ["    return sys.argv"], "new_lines": ["    return list(sys.argv)"]}],
    }
    assert _risk([logic])["risk"] == "MEDIUM"
    assert _risk([logic], "LINT_ERROR")["risk"] == "MEDIUM"  # beyond import removal
    auth = {"app/auth.py": b"def ok(u):\n    return u\n"}
    assert (
        _risk(
            [
                {
                    "path": "app/auth.py",
                    "hunks": [{"start_line": 2, "old_lines": ["    return u"], "new_lines": ["    return bool(u)"]}],
                }
            ],
            base=auth,
        )["risk"]
        == "HIGH"
    )
    lock = {"requirements.txt": b"flask==2.0\n"}
    assert (
        _risk(
            [
                {
                    "path": "requirements.txt",
                    "hunks": [{"start_line": 1, "old_lines": ["flask==2.0"], "new_lines": ["flask==3.0"]}],
                }
            ],
            base=lock,
        )["risk"]
        == "HIGH"
    )
    assert _risk([EDIT], "SECURITY_FINDING")["risk"] == "HIGH"


@pytest.mark.parametrize(
    ("base", "edit", "why"),
    [
        (
            {"tests/test_a.py": b"def test():\n    assert f() == 1\n"},
            {
                "path": "tests/test_a.py",
                "hunks": [{"start_line": 2, "old_lines": ["    assert f() == 1"], "new_lines": ["    f()"]}],
            },
            "removes test assertions",
        ),
        (
            {"tests/test_a.py": b"def test():\n    assert 1\n"},
            {
                "path": "tests/test_a.py",
                "hunks": [{"start_line": 1, "old_lines": [], "new_lines": ["@pytest.mark.skip"]}],
            },
            "skip",
        ),
        (
            {"a.py": b"x = f()\n"},
            {
                "path": "a.py",
                "hunks": [{"start_line": 1, "old_lines": ["x = f()"], "new_lines": ["x = f()  # type: ignore"]}],
            },
            "suppression",
        ),
        (
            {"ruff.toml": b"line-length = 100\n"},
            {
                "path": "ruff.toml",
                "hunks": [{"start_line": 1, "old_lines": ["line-length = 100"], "new_lines": ["line-length = 300"]}],
            },
            "configuration",
        ),
        (
            {"api.py": b"def r(user=Depends(get_current_user)):\n    return 1\n"},
            {
                "path": "api.py",
                "hunks": [
                    {
                        "start_line": 1,
                        "old_lines": ["def r(user=Depends(get_current_user)):"],
                        "new_lines": ["def r():"],
                    }
                ],
            },
            "authentication",
        ),
        (
            {"a.py": b"audit.record(db, action='x')\n"},
            {
                "path": "a.py",
                "hunks": [{"start_line": 1, "old_lines": ["audit.record(db, action='x')"], "new_lines": ["pass"]}],
            },
            "audit",
        ),
        (
            {"a.py": b"r = get(u)\n"},
            {
                "path": "a.py",
                "hunks": [{"start_line": 1, "old_lines": ["r = get(u)"], "new_lines": ["r = get(u, verify=False)"]}],
            },
            "security",
        ),
        (
            {"a.py": b"k = None\n"},
            {
                "path": "a.py",
                "hunks": [{"start_line": 1, "old_lines": ["k = None"], "new_lines": ["k = 'AKIAABCDEFGHIJKLMNOP'"]}],
            },
            "secret",
        ),
        ({"tests/test_a.py": b"def test():\n    assert 1\n"}, {"path": "tests/test_a.py", "op": "delete"}, "deleting"),
    ],
)
def test_prohibited_changes(base, edit, why):
    result = _risk([edit], base=base)
    assert result["risk"] == "PROHIBITED" and any(why in p for p in result["prohibited"]), result


# ── classification and diagnosis ─────────────────────────────────────────────


def _f(check, rule, **kw):
    return {
        "id": "f1",
        "check_id": check,
        "rule": rule,
        "severity": "high",
        "kind": "tool_result",
        "title": "t",
        "path": "a.py",
        "line_start": 1,
        **kw,
    }


def test_classification_uses_evidence_and_separates_environment():
    assert classify.classify([_f("build", "build.syntax_error")], [])["category"] == "SYNTAX_ERROR"
    assert classify.classify([_f("tests", "tests.collection_error")], [])["category"] == "TEST_COLLECTION_ERROR"
    assert classify.classify([_f("secrets", "secret.aws")], [])["category"] == "SECRET_EXPOSURE"
    env = classify.classify([], [{"check_id": "tests", "status": "error", "reason_code": "DEPENDENCIES_UNAVAILABLE"}])
    assert env["category"] == "ENVIRONMENT_FAILURE" and not env["source_repairable"]
    sb = classify.classify([], [{"check_id": "build", "status": "blocked", "reason_code": "SANDBOX_UNAVAILABLE"}])
    assert sb["category"] == "SANDBOX_FAILURE"
    rl = classify.classify([], [{"check_id": "tests", "status": "timed_out", "reason_code": "DEADLINE_EXCEEDED"}])
    assert rl["category"] == "RESOURCE_LIMIT"
    mixed = classify.classify(
        [_f("lint", "ruff.F401")],
        [{"check_id": "typecheck", "status": "not_supported", "reason_code": "TOOL_UNAVAILABLE"}],
    )
    assert mixed["category"] == "LINT_ERROR" and mixed["environment_factors"]
    manual = classify.classify([], [], reported_category="TYPE_ERROR")
    assert manual["category"] == "TYPE_ERROR" and manual["verified"] is False
    assert classify.classify([], [])["category"] == "UNKNOWN"


def test_diagnosis_keeps_facts_and_hypotheses_apart():
    pol = rpolicy.DEFAULT_POLICY.view()
    ctx = {
        "targets": [{**_f("tests", "tests.failure"), "evidence_ids": ["e1"]}],
        "checks": [],
        "excerpts": [{"path": "a.py"}],
        "declared_dependencies": [],
    }
    cls = classify.classify(ctx["targets"], [])
    d = diagnosis.deterministic(cls, ctx, pol)
    assert d["probable_root_cause"]["basis"] == "unknown" and d["needs_hypotheses"]
    merged = diagnosis.merge_hypotheses(
        d,
        {"hypotheses": [{"statement": "off by one", "confidence": "high", "evidence": ["a.py"]}]},
        agent_ref="a@1",
        execution_id="x",
    )
    assert merged["probable_root_cause"]["basis"] == "hypothesis"
    assert merged["observations"] == d["observations"]  # facts unchanged
    assert (
        diagnosis.merge_hypotheses(
            d, {"hypotheses": [], "insufficient_evidence": True}, agent_ref="a", execution_id=None
        )["repairability"]
        == "insufficient_evidence"
    )
    lint = diagnosis.deterministic(
        classify.classify([_f("lint", "ruff.F401")], []), {**ctx, "targets": [_f("lint", "ruff.F401")]}, pol
    )
    assert lint["probable_root_cause"]["basis"] == "tool_result" and not lint["needs_hypotheses"]
    env = diagnosis.deterministic(
        classify.classify([], [{"check_id": "x", "status": "error", "reason_code": "TOOL_UNAVAILABLE"}]),
        {**ctx, "targets": []},
        pol,
    )
    assert env["repairability"] == "not_source_repairable" and env["recommended_action"] == "fix_environment"


# ── comparison and outcomes ──────────────────────────────────────────────────


def _fd(fid, check, rule, path, line, fp=None, kind="tool_result", sev="low", test_id=None):
    return {
        "id": fid,
        "fingerprint": fp or f"{check}{rule}{path}{line}",
        "check_id": check,
        "rule": rule,
        "path": path,
        "line_start": line,
        "severity": sev,
        "kind": kind,
        "title": rule,
        "evidence": {"test_id": test_id} if test_id else {},
    }


META = {
    "id": "q",
    "profile_key": "quick@1",
    "guardian_version": "qg-1.0",
    "status": "completed",
    "revision_sha256": "R",
    "gate_outcome": "PASS",
}
PASS_CHECKS = [{"check_id": "lint", "status": "passed"}, {"check_id": "tests", "status": "passed"}]


def test_comparison_maps_lines_so_shifted_findings_are_not_new():
    patch = build([EDIT])["patch"]
    base_f = [_fd("t", "lint", "ruff.F401", "app/a.py", 1), _fd("o", "lint", "ruff.E741", "app/a.py", 5)]
    head_f = [_fd("h", "lint", "ruff.E741", "app/a.py", 4, fp="different")]  # moved up one line
    cmp = compare.compare(
        patch=patch,
        base_meta={**META, "id": "b"},
        head_meta=META,
        base_checks=PASS_CHECKS,
        head_checks=[{"check_id": "lint", "status": "failed"}],
        base_findings=base_f,
        head_findings=head_f,
        target_ids=["t"],
    )
    assert cmp["targets"] == [{"finding_id": "t", "result": "resolved"}]
    assert [r["id"] for r in cmp["remaining"]] == ["o"] and cmp["new"] == []


def test_outcomes():
    patch = build([EDIT])["patch"]
    base_f = [_fd("t", "lint", "ruff.F401", "app/a.py", 1)]

    def run(head_f, head_checks, *, gate="PASS", status="completed", revision="R", base_meta=None):
        cmp = compare.compare(
            patch=patch,
            base_meta=base_meta or {**META, "id": "b"},
            head_meta={**META, "gate_outcome": gate, "status": status, "revision_sha256": revision},
            base_checks=PASS_CHECKS,
            head_checks=head_checks,
            base_findings=base_f,
            head_findings=head_f,
            target_ids=["t"],
        )
        return compare.outcome(
            cmp,
            head_meta={**META, "gate_outcome": gate, "status": status, "revision_sha256": revision},
            expected_revision="R",
            blocking_fingerprints=set(),
        )["outcome"]

    assert run([], PASS_CHECKS) == "VERIFIED"
    assert run([], PASS_CHECKS, gate="FAIL") == "PARTIALLY_VERIFIED"
    assert run([], PASS_CHECKS, gate="INCOMPLETE") == "INCOMPLETE_VERIFICATION"
    assert (
        run(
            [],
            [{"check_id": "lint", "status": "not_supported"}, {"check_id": "tests", "status": "passed"}],
            gate="INCOMPLETE",
        )
        == "INCOMPLETE_VERIFICATION"
    )  # skipped/unsupported never counts as passed
    assert run([_fd("x", "lint", "ruff.F401", "app/a.py", 1)], PASS_CHECKS) == "FAILED_VERIFICATION"
    assert (
        run(
            [_fd("n", "tests", "tests.failure", None, None, test_id="t::x")],
            [{"check_id": "lint", "status": "passed"}, {"check_id": "tests", "status": "failed"}],
            gate="FAIL",
        )
        == "FAILED_VERIFICATION"
    )  # new failing test and a check regression
    assert run([], PASS_CHECKS, revision="OTHER") == "INCOMPLETE_VERIFICATION"  # wrong revision rejected
    assert run([], PASS_CHECKS, status="failed") == "INCOMPLETE_VERIFICATION"
    incomparable = {**META, "id": "b", "profile_key": "standard@1"}
    assert run([], PASS_CHECKS, base_meta=incomparable) == "INCOMPLETE_VERIFICATION"


# ── state machine and policy ─────────────────────────────────────────────────


def test_state_machine():
    check_transition("CREATED", "ANALYZING")
    for bad in (
        ("CREATED", "VERIFIED"),
        ("PROPOSAL_READY", "APPLYING"),
        ("AWAITING_APPROVAL", "APPLYING"),
        ("CANCELLED", "ANALYZING"),
        ("VERIFIED", "APPLYING"),
        ("APPLIED", "VERIFIED"),
    ):
        with pytest.raises(IllegalTransition):
            check_transition(*bad)
    # VERIFIED is reachable only from VERIFYING.
    assert [s for s, targets in TRANSITIONS.items() if "VERIFIED" in targets] == ["VERIFYING"]


def test_policy_parsing_is_strict():
    assert rpolicy.parse(None).version == "default-1"
    with pytest.raises(Exception):  # noqa: B017
        rpolicy.parse({"auto_approve": True})
    with pytest.raises(Exception):  # noqa: B017
        rpolicy.parse({"allowed_risk_levels": ["PROHIBITED"]})
    assert rpolicy.parse({"rollback": "automatic_on_failed_verification"}).rollback.startswith("automatic")


def test_quality_delegation_must_match_exactly():
    from src.quality.harness import HARNESSES
    from src.quality.models import QualityRun
    from src.workflows.quality import delegation_matches

    sha = next(iter(HARNESSES.values())).sha256
    plan = {"executions": [{"harness": {"sha256": sha}}]}
    d = {"source": "recovery:x", "revision_sha256": "R", "profile_key": "quick@1", "harness_sha256": [sha]}
    row = QualityRun(revision_sha256="R", profile_id="quick", profile_version=1, approval_delegation=d)
    assert delegation_matches(row, plan) == d
    for change in ({"revision_sha256": "S"}, {"profile_key": "standard@1"}, {"harness_sha256": []}, {"source": ""}):
        row.approval_delegation = {**d, **change}
        assert delegation_matches(row, plan) is None
    row.approval_delegation = None
    assert delegation_matches(row, plan) is None


def test_recovery_never_executes_or_reaches_the_network():
    forbidden = {"subprocess", "socket", "urllib.request", "http.client", "requests", "httpx"}
    for path in [
        *pathlib.Path("src/recovery").glob("*.py"),
        pathlib.Path("src/workflows/recovery.py"),
        pathlib.Path("src/workflows/recovery_api.py"),
        pathlib.Path("src/workflows/recovery_tools.py"),
    ]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name for a in node.names} & forbidden, path
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "") not in forbidden, path
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("eval", "exec"), path
    text = pathlib.Path("src/workflows/recovery.py").read_text(encoding="utf-8")
    assert "create_execution(" in text and "backend.run" not in text


def test_harness_refuses_symlink_and_hardlink_escapes(tmp_path):
    """The harness's path guards (BuildSphere code, loaded only for this check) against real links."""
    import os

    tree = ast.parse(harness._PROGRAM)
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("target", "read_regular")]
    root = tmp_path / "work"
    (root / "app").mkdir(parents=True)
    (root / "app" / "ok.py").write_bytes(b"x\n")
    outside = tmp_path / "secret.txt"
    outside.write_text("s\n")
    namespace: dict = {"os": os, "stat": __import__("stat"), "ROOT": os.path.realpath(root)}
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "harness", "exec"), namespace)  # noqa: S102
    target, read_regular = namespace["target"], namespace["read_regular"]
    assert read_regular(target("app/ok.py")) == b"x\n"
    for bad in ("../secret.txt", "/etc/passwd", "app/../../secret.txt", "a\\b", "a\x00b"):
        with pytest.raises(ValueError):
            target(bad)
    os.link(outside, root / "app" / "hard.py")
    with pytest.raises(ValueError, match="hard link"):
        read_regular(target("app/hard.py"))
    try:
        os.symlink(outside, root / "app" / "link.py")
        os.symlink(tmp_path, root / "dirlink", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("creating symlinks is not permitted on this host")
    with pytest.raises(ValueError):
        target("app/link.py")
    with pytest.raises(ValueError):
        target("dirlink/secret.txt")
