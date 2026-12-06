"""
Repair risk evaluation (Phase 8): deterministic, explainable, conservative.

PROHIBITED (never approvable): weakening tests (removed assertions, added
skips/xfails, deleted test files), adding lint/type/security suppressions,
changing lint/type/test/quality configuration or architecture policy,
removing authentication/authorization or audit calls, disabling TLS or
opening CORS, adding secret-like material.

HIGH (explicit acknowledgement required): authentication, authorization,
cryptography, secrets, migrations/schema, payment/billing, infrastructure,
dependency manifests and lockfiles, and the security/migration/architecture
categories. MEDIUM: local logic and type changes, new or deleted files,
multi-file or larger changes. LOW: syntax fixes of a few lines in one file,
unused-import removal, whitespace-only formatting.
"""

import posixpath
import re
from typing import Any

from src.project_intel import inventory
from src.quality import secrets as qsecrets

from .contracts import RISK_RANK

_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)(/|$)|(^|/)test_[^/]*\.py$|_test\.py$|\.(test|spec)\.[jt]sx?$")
_SKIP = re.compile(r"pytest\.mark\.(skip|skipif|xfail)|pytest\.(skip|xfail)\(|unittest\.skip|@skip\b|\.skipTest\(")
_ASSERT = re.compile(r"\bassert\b|self\.assert\w*\(|pytest\.raises\(|expect\(")
_SUPPRESS = re.compile(r"#\s*(noqa|type:\s*ignore|nosec|pylint:\s*disable|pyright:\s*ignore)|eslint-disable|@ts-ignore")
_AUTH = re.compile(
    r"get_current_user|require_api_key|login_required|permission_required|requires_auth|"
    r"authorize|authenticate|verify_password|check_password|require_project|get_admin_project|"
    r"get_authorized_project|csrf|require_admin|require_role|require_permission|require_owner|has_permission|"
    r"check_permission|is_authorized|require_initiator_or_admin",
    re.I,
)
_AUDIT = re.compile(r"audit\.record\(|audit_log|AuditLog\(")
_WEAKEN = re.compile(
    r"verify\s*=\s*False|CERT_NONE|allow_origins\s*=\s*\[\s*['\"]\*['\"]|"
    r"rejectUnauthorized\s*:\s*false|DEBUG\s*=\s*True|shell\s*=\s*True"
)
_CONFIG_FILES = frozenset(
    {
        "ruff.toml",
        ".ruff.toml",
        "mypy.ini",
        ".mypy.ini",
        "setup.cfg",
        "tox.ini",
        "pytest.ini",
        ".flake8",
        ".pylintrc",
        "pylintrc",
        ".coveragerc",
        ".eslintrc",
        ".eslintrc.json",
        ".eslintrc.js",
        "tsconfig.json",
        ".pre-commit-config.yaml",
        "conftest.py",
    }
)
_HIGH_PATH = re.compile(
    r"auth|security|crypt|permission|rbac|acl|session|token|secret|password|payment|billing|"
    r"invoice|migrations?/|alembic|/versions/|dockerfile|docker-compose|\.github/|terraform|"
    r"\.tf$|k8s|helm|nginx|\.env",
    re.I,
)
_HIGH_CONTENT = re.compile(
    r"hashlib|hmac|\bjwt\b|bcrypt|argon2|scrypt|\bcrypt\b|secrets\.|password|token|"
    r"private_key|SECRET|encrypt|decrypt|signature",
    re.I,
)
CATEGORY_FLOOR = {
    "SECURITY_FINDING": "HIGH",
    "MIGRATION_FAILURE": "HIGH",
    "ARCHITECTURE_VIOLATION": "HIGH",
    "TEST_FAILURE": "MEDIUM",
    "TEST_COLLECTION_ERROR": "MEDIUM",
    "TYPE_ERROR": "MEDIUM",
    "BUILD_FAILURE": "MEDIUM",
    "API_CONTRACT_VIOLATION": "MEDIUM",
    "UNKNOWN": "MEDIUM",
    "SYNTAX_ERROR": "LOW",
    "LINT_ERROR": "LOW",
    "FORMATTING_ERROR": "LOW",
}


def _changes(f: dict[str, Any], before: str) -> tuple[list[str], list[str]]:
    if f["op"] == "create":
        return [], f["content"].split("\n")
    if f["op"] == "delete":
        return before.split("\n"), []
    removed, added = [], []
    for h in f["hunks"]:
        removed += h["old_lines"]
        added += h["new_lines"]
    return removed, added


def _config_change(path: str, removed: list[str], added: list[str]) -> bool:
    name = posixpath.basename(path).lower()
    if name in _CONFIG_FILES or path.startswith(".buildsphere/"):
        return True
    if name == "pyproject.toml":
        touched = "\n".join(removed + added)
        return bool(re.search(r"\b(ruff|mypy|pytest|coverage|pylint|flake8|black|isort|bandit)\b", touched))
    return False


def evaluate(patch: dict[str, Any], category: str, base_texts: dict[str, str]) -> dict[str, Any]:
    level = CATEGORY_FLOOR.get(category, "MEDIUM")
    reasons = [f"category {category}: at least {level}"]
    prohibited: list[str] = []

    def raise_to(target: str, why: str) -> None:
        nonlocal level
        if RISK_RANK[target] > RISK_RANK[level]:
            level = target
        reasons.append(f"{target}: {why}")

    total_changed = 0
    whitespace_or_imports_only = True
    for f in patch["files"]:
        path = f["path"]
        before = base_texts.get(path, "")
        removed, added = _changes(f, before)
        total_changed += max(len(removed), len(added))
        is_test = bool(_TEST_PATH.search(path))
        if is_test and f["op"] == "delete":
            prohibited.append(f"{path}: deleting a test file")
        if is_test and sum(bool(_ASSERT.search(x)) for x in removed) > sum(bool(_ASSERT.search(x)) for x in added):
            prohibited.append(f"{path}: removes test assertions")
        if any(_SKIP.search(x) for x in added):
            prohibited.append(f"{path}: adds a test skip/xfail")
        if any(_SUPPRESS.search(x) for x in added):
            prohibited.append(f"{path}: adds a lint/type/security suppression comment")
        if _config_change(path, removed, added):
            prohibited.append(f"{path}: changes lint/type/test/quality configuration or policy")
        if sum(bool(_AUTH.search(x)) for x in removed) > sum(bool(_AUTH.search(x)) for x in added):
            prohibited.append(f"{path}: removes an authentication/authorization check")
        if sum(bool(_AUDIT.search(x)) for x in removed) > sum(bool(_AUDIT.search(x)) for x in added):
            prohibited.append(f"{path}: removes audit logging")
        if any(_WEAKEN.search(x) for x in added):
            prohibited.append(f"{path}: disables a security control")
        if any(qsecrets.redact(x) != x for x in added):
            prohibited.append(f"{path}: adds secret-like material")
        if inventory.classify(path, inventory.detect_language(path)) == "dependencies":
            raise_to("HIGH", f"{path}: dependency manifest or lockfile change")
        if _HIGH_PATH.search(path):
            raise_to("HIGH", f"{path}: security-, data- or infrastructure-sensitive path")
        if any(_HIGH_CONTENT.search(x) for x in removed + added):
            raise_to("HIGH", f"{path}: touches cryptography, credentials or tokens")
        if f["op"] in ("create", "delete"):
            raise_to("MEDIUM", f"{path}: {f['op']}s a file")
            whitespace_or_imports_only = False
        elif not (
            ["".join(x.split()) for x in removed] == ["".join(x.split()) for x in added]
            or all(re.match(r"\s*(from\s+[\w.]+\s+)?import\s", x) for x in removed + added)
        ):
            whitespace_or_imports_only = False
    if len(patch["files"]) > 1:
        raise_to("MEDIUM", f"{len(patch['files'])} files change")
    if total_changed > 20:
        raise_to("MEDIUM", f"{total_changed} changed lines")
    if category == "SYNTAX_ERROR" and total_changed > 5:
        raise_to("MEDIUM", "a syntax fix larger than 5 lines")
    if category in ("LINT_ERROR", "FORMATTING_ERROR") and not whitespace_or_imports_only:
        raise_to("MEDIUM", "changes beyond whitespace or import removal")
    if prohibited:
        level = "PROHIBITED"
    return {"risk": level, "reasons": reasons, "prohibited": prohibited, "changed_lines": total_changed}
