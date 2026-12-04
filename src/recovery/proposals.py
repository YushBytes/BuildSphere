"""
Repair proposals (Phase 8): what a person approves.

The proposal hash binds the case, proposal revision, base revision, every
changed file (path, operation, base and new content hashes), the patch hash,
the risk level, the sandbox application plan (harness, image, limits, exact
command hash) and the verification plan (Quality Guardian profile, curated
harness hashes, predicted repaired revision, target findings). Change any of
them and the hash changes, so an older approval no longer applies.
"""

from typing import Any

from src.config import get_settings
from src.intelligence.contracts import sha256_hex
from src.quality.harness import HARNESSES

from . import harness
from .contracts import SCHEMA_PROPOSAL


def apply_plan(patch: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    image = s.quality_base_image if s.quality_base_image in s.sandbox_images else "python-3.12"
    return {
        "harness": harness.LABEL,
        "harness_template_sha256": harness.TEMPLATE_SHA256,
        "image": image,
        "image_ref": s.sandbox_images.get(image),
        "command_sha256": harness.command_sha256(patch),
        "network": "none",
        "limits": {
            "wall_clock_seconds": int(policy["max_execution_seconds"]),
            "memory_mib": 512,
            "max_processes": 64,
            "cpu_millicores": 1000,
        },
        "outputs": [
            {
                "path": harness.OUT_DIR,
                "name": "repair",
                "media_type": "application/octet-stream",
                "max_bytes": 10 * 1024 * 1024,
            }
        ],
        "runtime": "Assembly Sandbox (gVisor runsc required in production)",
    }


def verification_plan(
    *,
    profile_key: str,
    expected_revision: str,
    baseline_run_id: str | None,
    target_fingerprints: list[str],
    policy: dict[str, Any],
) -> dict[str, Any]:
    return {
        "system": "Quality Guardian",
        "profile_key": profile_key,
        "baseline_quality_run_id": baseline_run_id,
        "expected_revision_sha256": expected_revision,
        "harness_sha256": sorted({h.sha256 for h in HARNESSES.values()}),
        "target_fingerprints": sorted(target_fingerprints),
        "verified_only_if": [
            "the verification run completed on exactly the expected repaired revision",
            "every required check produced conclusive evidence",
            "every target finding is resolved (its check re-ran conclusively)",
            "no new blocking finding or check regression",
            "the quality gate passes",
        ],
        "on_failure": "automatic rollback"
        if policy["rollback"] == "automatic_on_failed_verification"
        else "the repair stays unaccepted until a person rolls it back or retries",
    }


def proposal_hash(doc: dict[str, Any]) -> str:
    return sha256_hex(
        {
            "schema": SCHEMA_PROPOSAL,
            "case_id": doc["case_id"],
            "revision": doc["revision"],
            "base_revision_sha256": doc["base_revision_sha256"],
            "expected_revision_sha256": doc["expected_revision_sha256"],
            "files": [{k: f[k] for k in ("path", "op", "base_sha256", "new_sha256")} for f in doc["files"]],
            "patch_sha256": doc["patch_sha256"],
            "risk": doc["risk"],
            "apply_plan": doc["apply_plan"],
            "verification_plan": doc["verification_plan"],
        }
    )


def assemble(
    *,
    case_id: str,
    revision: int,
    generated_by: str,
    built: dict[str, Any],
    risk: dict[str, Any],
    explanation: dict[str, Any],
    apply: dict[str, Any],
    verify: dict[str, Any],
) -> dict[str, Any]:
    patch = built["patch"]
    doc = {
        "schema": SCHEMA_PROPOSAL,
        "case_id": case_id,
        "revision": revision,
        "generated_by": generated_by,
        "base_revision_sha256": patch["base_revision_sha256"],
        "expected_revision_sha256": built["expected_revision_sha256"],
        "files": [
            {k: f.get(k) for k in ("path", "op", "base_sha256", "new_sha256", "new_size", "reason")}
            for f in patch["files"]
        ],
        "patch_sha256": built["patch_sha256"],
        "changed_lines": built["changed_lines"],
        "risk": risk["risk"],
        "risk_reasons": risk["reasons"] + [f"PROHIBITED: {p}" for p in risk["prohibited"]],
        "explanation": explanation,
        "apply_plan": apply,
        "verification_plan": verify,
        "staleness": "Invalid if the base workspace revision or any base file hash changes, or a newer proposal "
        "revision exists.",
    }
    doc["proposal_sha256"] = proposal_hash(doc)
    return doc
