"""
Dependency vulnerability analysis (Phase 7).

Vulnerability intelligence comes ONLY from an offline advisory bundle that an
operator installs (`QUALITY_ADVISORY_DB`: OSV-format records in a BuildSphere
bundle that records its source, version and generation time). Nothing is
fetched at scan time and no URL from package metadata is ever contacted.

Results per dependency are three-valued:
- vulnerable: an advisory affects this exact version;
- no_known_vulnerabilities: exact version, ecosystem covered by the bundle, no match
  (NOT a statement that the package is safe);
- unknown: version not exact (no lockfile/pin), unordered version, or ecosystem
  not covered by the bundle.
No bundle configured -> the scan is INCOMPLETE (SCAN_INCOMPLETE), never "clean".
"""

import hashlib
import json
import math
import posixpath
import re
import threading
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.config import get_settings
from src.project_intel import dependencies as manifests

from . import versions
from .contracts import finding

CHECK = "dependency_vulnerabilities"
BUNDLE_SCHEMA = "buildsphere.advisory-bundle/1"
MAX_BUNDLE_BYTES = 512 * 1024 * 1024
ECOSYSTEMS = {"pypi": "PyPI", "npm": "npm", "cargo": "crates.io", "go": "Go", "maven": "Maven", "nuget": "NuGet"}
UNSUPPORTED_LOCKFILES = {
    "yarn.lock": "npm",
    "pnpm-lock.yaml": "npm",
    "gradle.lockfile": "maven",
    "packages.lock.json": "nuget",
    "go.sum": "go",
}


class AdvisoryBundle:
    def __init__(self, doc: dict[str, Any], sha256: str, path: str):
        self.source = str(doc.get("source") or "unspecified")
        self.version = str(doc.get("version") or "unspecified")
        self.generated_at = str(doc.get("generated_at") or "unspecified")
        self.ecosystems = set(doc.get("ecosystems") or [])
        self.sha256, self.path = sha256, path
        self.index: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        for adv in doc.get("advisories") or []:
            if adv.get("withdrawn"):
                continue
            for entry in adv.get("affected") or []:
                pkg = entry.get("package") or {}
                eco, name = pkg.get("ecosystem"), pkg.get("name")
                if eco and name:
                    self.index.setdefault((eco, normalize(eco, name)), []).append((adv, entry))
                    self.ecosystems.add(eco)

    def identity(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "version": self.version,
            "generated_at": self.generated_at,
            "sha256": self.sha256,
            "ecosystems": sorted(self.ecosystems),
        }


_CACHE: dict[tuple[str, float, int], AdvisoryBundle] = {}
_LOCK = threading.Lock()


class FeedUnavailable(Exception):
    pass


def load_bundle(path: str | None = None) -> AdvisoryBundle:
    raw_path = path if path is not None else get_settings().quality_advisory_db
    if not raw_path:
        raise FeedUnavailable("No vulnerability advisory database is configured (QUALITY_ADVISORY_DB).")
    p = Path(raw_path)
    try:
        st = p.stat()
    except OSError:
        raise FeedUnavailable("The configured advisory database is not readable.") from None
    if st.st_size > MAX_BUNDLE_BYTES:
        raise FeedUnavailable("The advisory database exceeds the size limit.")
    key = (str(p), st.st_mtime, st.st_size)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        data = p.read_bytes()
        try:
            doc = json.loads(data)
        except ValueError:
            raise FeedUnavailable("The advisory database is not valid JSON.") from None
        if not isinstance(doc, dict) or doc.get("schema") != BUNDLE_SCHEMA:
            raise FeedUnavailable(f"The advisory database must be a {BUNDLE_SCHEMA} document.")
        bundle = AdvisoryBundle(doc, hashlib.sha256(data).hexdigest(), str(p))
        _CACHE.clear()
        _CACHE[key] = bundle
        return bundle


def normalize(ecosystem: str, name: str) -> str:
    if ecosystem == "PyPI":
        return re.sub(r"[-_.]+", "-", name).lower()
    if ecosystem in ("npm", "NuGet"):
        return name.lower()
    return name


# ── exact dependency versions (manifests + lockfiles, parsed as data) ───────


def _pkg(
    eco: str,
    name: str,
    version: str | None,
    *,
    exact: bool,
    direct: bool | None,
    scope: str,
    source: str,
    line: int | None,
) -> dict[str, Any]:
    return {
        "ecosystem": eco,
        "name": name,
        "version": version,
        "exact": exact,
        "direct": direct,
        "scope": scope,
        "source": source,
        "line": line,
    }


def _line(text: str, needle: str) -> int | None:
    idx = text.find(needle)
    return text.count("\n", 0, idx) + 1 if idx >= 0 else None


def _lock_packages(path: str, text: str) -> tuple[str, list[dict[str, Any]]] | None:
    name = posixpath.basename(path).lower()
    out: list[dict[str, Any]] = []
    try:
        if name in ("poetry.lock", "uv.lock", "pdm.lock"):
            for p in tomllib.loads(text).get("package", []):
                if p.get("name") and p.get("version"):
                    out.append(
                        _pkg(
                            "PyPI",
                            p["name"],
                            str(p["version"]),
                            exact=True,
                            direct=None,
                            scope=str(p.get("category") or "locked"),
                            source=path,
                            line=_line(text, f'name = "{p["name"]}"'),
                        )
                    )
            return "PyPI", out
        if name == "pipfile.lock":
            doc = json.loads(text)
            for section in ("default", "develop"):
                for n, meta in (doc.get(section) or {}).items():
                    ver = str((meta or {}).get("version") or "")
                    if ver.startswith("=="):
                        out.append(
                            _pkg(
                                "PyPI",
                                n,
                                ver[2:],
                                exact=True,
                                direct=None,
                                scope="runtime" if section == "default" else "development",
                                source=path,
                                line=_line(text, f'"{n}"'),
                            )
                        )
            return "PyPI", out
        if name == "package-lock.json":
            doc = json.loads(text)
            root = (doc.get("packages") or {}).get("") or {}
            direct = set(root.get("dependencies") or {}) | set(root.get("devDependencies") or {})
            if doc.get("packages"):
                for key, meta in doc["packages"].items():
                    if not key.startswith("node_modules/") or not isinstance(meta, dict) or meta.get("link"):
                        continue
                    n = key.rsplit("node_modules/", 1)[-1]
                    if meta.get("version"):
                        out.append(
                            _pkg(
                                "npm",
                                n,
                                str(meta["version"]),
                                exact=True,
                                direct=key == f"node_modules/{n}" and n in direct,
                                scope="development" if meta.get("dev") else "runtime",
                                source=path,
                                line=_line(text, f'"{key}"'),
                            )
                        )
            else:  # lockfileVersion 1

                def walk(deps: dict[str, Any], top: bool) -> None:
                    for n, meta in deps.items():
                        if isinstance(meta, dict) and meta.get("version"):
                            out.append(
                                _pkg(
                                    "npm",
                                    n,
                                    str(meta["version"]),
                                    exact=True,
                                    direct=top,
                                    scope="development" if meta.get("dev") else "runtime",
                                    source=path,
                                    line=_line(text, f'"{n}"'),
                                )
                            )
                            walk(meta.get("dependencies") or {}, False)

                walk(doc.get("dependencies") or {}, True)
            return "npm", out
        if name == "cargo.lock":
            for p in tomllib.loads(text).get("package", []):
                if p.get("name") and p.get("version") and str(p.get("source", "")).startswith("registry+"):
                    out.append(
                        _pkg(
                            "crates.io",
                            p["name"],
                            str(p["version"]),
                            exact=True,
                            direct=None,
                            scope="locked",
                            source=path,
                            line=_line(text, f'name = "{p["name"]}"'),
                        )
                    )
            return "crates.io", out
    except (ValueError, tomllib.TOMLDecodeError, TypeError, AttributeError):
        return None
    return None


def resolve(view: Any) -> dict[str, Any]:
    """Exact versions where the source states them; everything else is recorded as unknown."""
    texts: dict[str, str] = view.texts
    declared = []
    for path, text in sorted(texts.items()):
        result = manifests.analyze_manifest(path, text)
        if result is not None:
            declared.append(result)
    locked: dict[str, list[dict[str, Any]]] = {}
    lock_failures, unsupported = [], []
    for path, text in sorted(texts.items()):
        name = posixpath.basename(path).lower()
        if name in UNSUPPORTED_LOCKFILES:
            unsupported.append({"path": path, "ecosystem": ECOSYSTEMS[UNSUPPORTED_LOCKFILES[name]]})
            continue
        if name in ("poetry.lock", "uv.lock", "pdm.lock", "pipfile.lock", "package-lock.json", "cargo.lock"):
            got = _lock_packages(path, text)
            if got is None:
                lock_failures.append(path)
            else:
                locked.setdefault(got[0], []).extend(got[1])
    packages: list[dict[str, Any]] = []
    for pkgs in locked.values():
        packages += pkgs
    for m in declared:
        for d in m.get("dependencies", []):
            eco = ECOSYSTEMS.get(d["ecosystem"])
            if eco is None:
                continue
            spec = (d.get("spec") or "").strip()
            if eco in locked:
                hit = [p for p in locked[eco] if normalize(eco, p["name"]) == normalize(eco, d["name"])]
                for p in hit:
                    p["direct"] = True if p["direct"] is None else p["direct"] or True
                if hit:
                    continue
            version, exact = None, False
            if eco == "PyPI" and spec.startswith("==") and "*" not in spec and "," not in spec:
                version, exact = spec[2:].strip(), True
            elif eco == "Go" and spec:
                version, exact = spec, True
            elif eco in ("Maven", "NuGet", "crates.io", "npm") and spec and versions.key(eco, spec.lstrip("=")):
                version, exact = spec.lstrip("="), eco in ("Maven", "NuGet") or spec.startswith("=")
            packages.append(
                _pkg(
                    eco,
                    d["name"],
                    version if exact else None,
                    exact=exact,
                    direct=True,
                    scope=d.get("scope") or "runtime",
                    source=d["manifest"],
                    line=d.get("line"),
                )
            )
            if not exact:
                packages[-1]["declared_spec"] = spec or None
    for m in declared:
        if m.get("ecosystem") == "go":
            for p in packages:
                if p["ecosystem"] == "Go" and p["source"] == m["manifest"]:
                    p["direct"] = p["scope"] != "indirect"
    return {
        "packages": packages,
        "manifests": declared,
        "lockfiles": sorted(locked),
        "lockfile_failures": lock_failures,
        "unsupported_lockfiles": unsupported,
    }


# ── severity ─────────────────────────────────────────────────────────────────

_CVSS3 = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}


def _roundup(x: float) -> float:
    i = round(x * 100000)
    return i / 100000.0 if i % 10000 == 0 else (math.floor(i / 10000) + 1) / 10.0


def cvss3_base_score(vector: str) -> float | None:
    """CVSS v3.0/v3.1 base score from a vector string (FIRST specification); None if it does not parse."""
    if not vector.startswith(("CVSS:3.0/", "CVSS:3.1/")):
        return None
    try:
        m = dict(part.split(":", 1) for part in vector.split("/")[1:])
        scope_changed = m["S"] == "C"
        pr = {"N": 0.85, "L": 0.68 if scope_changed else 0.62, "H": 0.5 if scope_changed else 0.27}[m["PR"]]
        iss = 1 - (1 - _CVSS3["C"][m["C"]]) * (1 - _CVSS3["I"][m["I"]]) * (1 - _CVSS3["A"][m["A"]])
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 if scope_changed else 6.42 * iss
        exploit = 8.22 * _CVSS3["AV"][m["AV"]] * _CVSS3["AC"][m["AC"]] * pr * _CVSS3["UI"][m["UI"]]
    except (KeyError, ValueError):
        return None
    if impact <= 0:
        return 0.0
    return _roundup(min(1.08 * (impact + exploit), 10)) if scope_changed else _roundup(min(impact + exploit, 10))


def advisory_severity(adv: dict[str, Any]) -> tuple[str, str]:
    """(severity, source). Unrated advisories are reported as 'medium' and labelled unrated, never as rated."""
    label = str((adv.get("database_specific") or {}).get("severity") or "").upper()
    mapped = {"CRITICAL": "critical", "HIGH": "high", "MODERATE": "medium", "MEDIUM": "medium", "LOW": "low"}
    if label in mapped:
        return mapped[label], "advisory database label"
    for sev in adv.get("severity") or []:
        score = cvss3_base_score(str(sev.get("score") or ""))
        if score is not None:
            band = (
                "critical"
                if score >= 9
                else "high"
                if score >= 7
                else "medium"
                if score >= 4
                else "low"
                if score > 0
                else "info"
            )
            return band, f"CVSS {score} ({sev.get('type')})"
    return "medium", "unrated (no severity in the advisory; reported as medium)"


def _fixed(entry: dict[str, Any]) -> list[str]:
    return sorted(
        {str(ev["fixed"]) for r in entry.get("ranges") or [] for ev in r.get("events") or [] if "fixed" in ev}
    )


def scan(view: Any, bundle: AdvisoryBundle | None) -> tuple[str, str | None, list[dict[str, Any]], dict[str, Any]]:
    """Returns (status, reason_code, findings, details)."""
    resolved = resolve(view)
    packages = resolved["packages"]
    if not resolved["manifests"] and not resolved["lockfiles"] and not resolved["unsupported_lockfiles"]:
        return "not_applicable", None, [], {**resolved, "results": []}
    findings: list[dict[str, Any]] = []
    for m in resolved["manifests"]:  # declaration hygiene (static indicators, never blocking by default)
        for d in m.get("dependencies", []):
            spec = (d.get("spec") or "").strip()
            if spec in ("*", "latest", "x") or spec.startswith(("git+", "http:", "https:", "file:", "github:")):
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="dependency.unbounded_or_url_source",
                        category="dependencies",
                        severity="medium",
                        confidence="high",
                        kind="static_indicator",
                        title="Dependency allows any version or bypasses the registry",
                        description=f"{d['name']} is declared as '{spec[:120]}'.",
                        path=d["manifest"],
                        line_start=d.get("line"),
                        recommendation="Pin a version range from the registry and lock it.",
                        evidence={"dependency": d["name"], "spec": spec[:200]},
                        extra=d["name"],
                    )
                )
    scanned_at = datetime.now(UTC).isoformat()
    results = []
    if bundle is None:
        for p in packages:
            results.append({**p, "result": "unknown", "reason": "no advisory database"})
        details = {**resolved, "results": results, "feed": None, "scanned_at": scanned_at}
        return "incomplete", "SCAN_INCOMPLETE", findings, details
    for p in packages:
        eco, version = p["ecosystem"], p["version"]
        if not p["exact"] or not version:
            results.append({**p, "result": "unknown", "reason": "version not exact (no lockfile entry or pin)"})
            continue
        if eco not in bundle.ecosystems:
            results.append({**p, "result": "unknown", "reason": f"ecosystem {eco} not covered by the database"})
            continue
        matches, unknown = [], False
        for adv, entry in bundle.index.get((eco, normalize(eco, p["name"])), []):
            hit = versions.affected(eco, version, entry)
            if hit is None:
                unknown = True
            elif hit:
                matches.append((adv, entry))
        if matches:
            ids = []
            for adv, entry in matches:
                severity, sev_source = advisory_severity(adv)
                ids.append(adv.get("id"))
                findings.append(
                    finding(
                        check_id=CHECK,
                        rule="dependency.known_vulnerability",
                        category="dependencies",
                        severity=severity,
                        confidence="high",
                        kind="scanner_result",
                        title=f"{p['name']} {version}: {adv.get('id')}",
                        description=(
                            str(adv.get("summary") or adv.get("details") or "Known vulnerability")[:600]
                            + f" (severity: {sev_source})"
                        ),
                        path=p["source"],
                        line_start=p.get("line"),
                        recommendation=("Upgrade to a fixed version: " + ", ".join(_fixed(entry)[:5]))
                        if _fixed(entry)
                        else "No fixed version is listed; assess exposure and mitigations.",
                        evidence={
                            "advisory_id": adv.get("id"),
                            "aliases": (adv.get("aliases") or [])[:10],
                            "package": p["name"],
                            "ecosystem": eco,
                            "version": version,
                            "affected_ranges": (entry.get("ranges") or [])[:5],
                            "fixed_versions": _fixed(entry)[:10],
                            "severity_source": sev_source,
                            "direct": p["direct"],
                            "feed_version": bundle.version,
                            "feed_sha256": bundle.sha256,
                        },
                        extra=f"{p['name']}|{version}|{adv.get('id')}",
                    )
                )
            results.append({**p, "result": "vulnerable", "advisories": ids})
        elif unknown:
            results.append({**p, "result": "unknown", "reason": "a version range could not be evaluated"})
        else:
            results.append({**p, "result": "no_known_vulnerabilities"})
    details = {**resolved, "results": results, "feed": bundle.identity(), "scanned_at": scanned_at}
    unknown_runtime = [
        r for r in results if r["result"] == "unknown" and r.get("scope") not in ("development", "dev", "test")
    ]
    if unknown_runtime or resolved["lockfile_failures"] or resolved["unsupported_lockfiles"]:
        return "incomplete", "VERSIONS_UNKNOWN", findings, details
    return "completed", None, findings, details
