"""
Delivery eligibility (Phase 9): deterministic rules evaluated before any
repository or deployment operation. An LLM or agent never participates.

By default a revision is deliverable only when its Quality Guardian run
completed on exactly that revision, the latest gate decision is PASS, the
profile meets the policy's minimum, a referenced recovery case is VERIFIED for
that same revision and run with a valid approval, and the repository and
branch are authorized. A FAIL/BLOCKED/INCOMPLETE gate can only be overridden by
an explicit, audited admin waiver under a policy that allows waivers.
"""

import fnmatch
from typing import Any

from .policy import PROFILE_RANK


def _p(problems: list[dict[str, Any]], code: str, message: str) -> None:
    problems.append({"code": code, "message": message})


def evaluate(
    *,
    quality: dict[str, Any],
    manifest_ok: bool,
    manifest_problem: str | None,
    recovery: dict[str, Any] | None,
    policy: dict[str, Any],
    repository: dict[str, Any],
    branch: str,
    branch_mode: str,
    branch_info: dict[str, Any] | None,
    waiver_reason: str | None,
) -> dict[str, Any]:
    problems: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail})

    # Source revision and quality evidence.
    check("quality_run_completed", quality["status"] == "completed", f"quality run is {quality['status']}")
    if quality["status"] != "completed":
        _p(problems, "QUALITY_RUN_NOT_COMPLETED", "The quality run has not completed.")
    check(
        "manifest_verified", manifest_ok, manifest_problem or "input manifest hash-verified and reproduces the revision"
    )
    if not manifest_ok:
        _p(problems, "SOURCE_REVISION_INVALID", manifest_problem or "The source revision could not be verified.")
    rank_ok = PROFILE_RANK.get(quality["profile_id"], -1) >= PROFILE_RANK[policy["required_quality_profile"]]
    check("quality_profile", rank_ok, f"{quality['profile_id']} vs required {policy['required_quality_profile']}")
    if not rank_ok:
        _p(
            problems,
            "QUALITY_PROFILE_INSUFFICIENT",
            f"The policy requires at least the {policy['required_quality_profile']} profile.",
        )
    gate = quality.get("gate_outcome")
    waiver_used = False
    check("quality_gate", gate == "PASS", f"latest gate decision: {gate}")
    if gate != "PASS":
        if waiver_reason and policy.get("allow_gate_waiver"):
            waiver_used = True
        else:
            _p(
                problems,
                "QUALITY_GATE_NOT_PASSED",
                f"The quality gate is {gate}; delivery is blocked"
                + ("" if not waiver_reason else " (the policy does not allow waivers)")
                + ".",
            )
    # Recovery provenance.
    if recovery is not None:
        ok = (
            recovery["state"] == "VERIFIED"
            and recovery.get("verification_quality_run_id") == quality["id"]
            and recovery.get("repaired_revision_sha256") == quality["revision_sha256"]
            and recovery.get("approval_valid")
        )
        check("recovery_verified", bool(ok), f"recovery case is {recovery['state']}")
        if not ok and policy.get("require_verified_recovery", True):
            _p(
                problems,
                "RECOVERY_NOT_VERIFIED",
                "The recovery case is not VERIFIED for exactly this revision and "
                "quality run, or its approval is no longer valid.",
            )
    # Repository and branch authorization.
    allowed = {r.lower() for r in policy.get("allowed_repositories", [])}
    repo_ok = repository["full_name"].lower() in allowed
    check("repository_authorized", repo_ok, repository["full_name"])
    if not repo_ok:
        _p(
            problems,
            "REPOSITORY_NOT_AUTHORIZED",
            f"{repository['full_name']} is not in the policy's allowed repositories.",
        )
    if repository.get("status") != "active":
        _p(problems, "REPOSITORY_NOT_ACTIVE", "The repository connection is not active.")
    branch_ok = any(fnmatch.fnmatchcase(branch, pat) for pat in policy.get("allowed_branches", []))
    is_default = branch == repository["default_branch"]
    protected = bool(branch_info and branch_info.get("protected"))
    if (is_default or protected) and policy.get("allow_default_branch"):
        branch_ok = True
    check(
        "branch_authorized",
        bool(branch_ok and (not (is_default or protected) or policy.get("allow_default_branch"))),
        branch,
    )
    if not branch_ok:
        _p(problems, "BRANCH_NOT_AUTHORIZED", f"{branch} does not match the policy's allowed branches.")
    if (is_default or protected) and not policy.get("allow_default_branch"):
        _p(
            problems,
            "DEFAULT_BRANCH_NOT_ALLOWED",
            "Direct delivery to the default or a protected branch is not permitted by the policy.",
        )
    if branch_mode == "new" and branch_info is not None:
        _p(problems, "BRANCH_EXISTS", f"Branch {branch} already exists; choose another name or branch_mode=existing.")
    if branch_mode == "existing":
        if branch_info is None:
            _p(problems, "BRANCH_NOT_FOUND", f"Branch {branch} does not exist.")
        if not policy.get("allow_existing_branch"):
            _p(problems, "EXISTING_BRANCH_NOT_ALLOWED", "The policy does not allow delivering to existing branches.")
    return {"eligible": not problems, "problems": problems, "checks": checks, "waiver_used": waiver_used}
