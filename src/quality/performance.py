"""
Performance signals (Phase 7): measurements this run actually observed (build
and test durations and limits from the sandbox jobs) plus static asset sizes
from the source. A single isolated run says nothing about production
performance; benchmarks are not executed (NOT_SUPPORTED: no benchmark
harness or stable runtime for repeated measurement exists yet).
"""

import posixpath
from typing import Any

from .contracts import finding

CHECK = "performance"
LARGE_ASSET_BYTES = 500 * 1024
_ASSET_EXT = (".js", ".mjs", ".css", ".wasm", ".map")
_BUILD_DIRS = ("dist/", "build/", "public/", "static/", "out/", ".next/")


def scan(view: Any, executions: list[dict[str, Any]]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    assets = []
    for f in view.files:
        lower = f.path.lower()
        if lower.endswith(_ASSET_EXT) and f.size_bytes >= LARGE_ASSET_BYTES:
            assets.append(
                {"path": f.path, "size_bytes": f.size_bytes, "in_build_dir": any(d in lower for d in _BUILD_DIRS)}
            )
            findings.append(
                finding(
                    check_id=CHECK,
                    rule="performance.large_static_asset",
                    category="performance",
                    severity="info",
                    confidence="high",
                    kind="recommendation",
                    title=f"Large static asset ({f.size_bytes // 1024} KiB)",
                    description=f"{posixpath.basename(f.path)} is {f.size_bytes} bytes in the source.",
                    path=f.path,
                    recommendation="Consider splitting, minifying or lazy-loading large assets.",
                    evidence={"size_bytes": f.size_bytes, "threshold_bytes": LARGE_ASSET_BYTES},
                )
            )
    measured = [e for e in executions if e.get("duration_ms") is not None]
    if not measured and not assets:
        return {
            "status": "not_applicable",
            "findings": [],
            "details": {
                "reason": "no executions were measured and no static assets were found",
                "benchmarks": "not_supported",
            },
        }
    return {
        "status": "completed",
        "findings": findings,
        "details": {
            "measurements": [
                {
                    "check_id": e["check_id"],
                    "duration_ms": e["duration_ms"],
                    "status": e["status"],
                    "limits": e.get("limits"),
                    "oom_killed": e.get("oom_killed", False),
                }
                for e in measured
            ],
            "large_assets": assets[:100],
            "benchmarks": "not_supported",
            "note": "Single isolated measurements under sandbox limits; not production performance.",
        },
    }
