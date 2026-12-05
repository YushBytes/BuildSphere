"""
Releases (Phase 9): deterministic identities, policy-driven versions and
release notes generated only from what is actually delivered.

- Identity: sha256(project, commit sha, revision) -> one release per delivered commit.
- Versions follow the policy: `commit` (commit-<sha12>), `date` (YYYY.MM.DD.<n>) or
  `explicit` (a person supplies it; it must match the policy pattern and be unused).
  No semantic version is ever invented.
- Notes list the delivered files, the quality evidence and the recovery provenance;
  nothing else is claimed.
"""

import re
from datetime import UTC, datetime
from typing import Any

from src.intelligence.contracts import sha256_hex

from .contracts import DeliveryError


def identity(project_id: str, commit_sha: str, revision_sha256: str) -> str:
    return sha256_hex(
        {
            "schema": "buildsphere.release-identity/1",
            "project": project_id,
            "commit": commit_sha,
            "revision": revision_sha256,
        }
    )


def version(
    policy: dict[str, Any], *, commit_sha: str, requested: str | None, existing: set[str], now: datetime | None = None
) -> str:
    mode = policy.get("version_policy", "commit")
    if mode == "explicit":
        if not requested:
            raise DeliveryError("VERSION_REQUIRED", "The policy requires an explicit release version.", 422)
        if not re.fullmatch(policy["explicit_version_pattern"], requested):
            raise DeliveryError("INVALID_VERSION", "The version does not match the policy's version pattern.", 422)
        chosen = requested
    elif requested:
        raise DeliveryError("VERSION_NOT_ALLOWED", f"The policy generates versions ({mode}); do not supply one.", 422)
    elif mode == "date":
        day = (now or datetime.now(UTC)).strftime("%Y.%m.%d")
        n = 1
        while f"{day}.{n}" in existing:
            n += 1
        chosen = f"{day}.{n}"
    else:
        chosen = f"commit-{commit_sha[:12]}"
    if chosen in existing:
        raise DeliveryError("DUPLICATE_RELEASE", f"Release version {chosen} already exists.")
    return chosen


def notes(
    *, case: dict[str, Any], changeset: dict[str, Any], quality: dict[str, Any], recovery: dict[str, Any] | None
) -> str:
    lines = [
        f"Release of commit {case['commit_sha']} (delivery case {case['id']}).",
        "",
        f"Verified by Quality Guardian run {quality['id']} ({quality['profile_id']}): gate "
        f"{quality.get('gate_outcome')}.",
        f"Source revision: {case['revision_sha256']}.",
    ]
    if recovery:
        lines.append(f"Includes repair from recovery case {recovery['id']} (outcome {recovery.get('outcome')}).")
    lines += ["", "Changed files:"]
    for f in changeset.get("files", []):
        if f.get("status") == "pending":
            lines.append(f"- {f['op']}: {f['path']}")
    if case.get("waiver"):
        lines += ["", "Delivered under a recorded quality-gate waiver: " + str(case["waiver"].get("reason"))]
    return "\n".join(lines) + "\n"
