"""
Dependency analysis from manifests and lockfiles (Phase 5). Files are parsed
as data; nothing is installed, fetched or executed (setup.py is NOT run:
it is reported as an unanalyzed dynamic manifest).

Supported: pyproject.toml (PEP 621, Poetry), requirements*.txt, Pipfile,
package.json, package-lock.json (v2/v3), Cargo.toml, Cargo.lock, go.mod,
pom.xml, build.gradle(.kts) (heuristic), *.csproj. No vulnerability
verdicts: that needs advisory feeds (Quality Guardian, later phase).
"""

import json
import posixpath
import re
import tomllib
import xml.etree.ElementTree as ET
from typing import Any

_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*([<>=!~^].*?)?\s*(?:;.*)?$")
_GRADLE = re.compile(
    r"""^\s*(implementation|api|compileOnly|runtimeOnly|testImplementation|testRuntimeOnly|"""
    r"""kapt|annotationProcessor)\s*\(?\s*['"]([^:'"]+):([^:'"]+)(?::([^'"]+))?['"]""",
    re.MULTILINE,
)
_GO_REQ = re.compile(r"^\s*([\w./-]+\.[\w./-]+)\s+(v[\w.+-]+)(\s*//\s*indirect)?", re.MULTILINE)


def _dep(ecosystem: str, name: str, spec: str | None, scope: str, manifest: str, line: int | None) -> dict[str, Any]:
    spec = (spec or "").strip() or None
    pinned = bool(spec and (spec.startswith("==") or re.fullmatch(r"v?\d+(\.\d+)*([.-][\w.]+)?", spec or "")))
    return {
        "ecosystem": ecosystem,
        "name": name,
        "spec": spec,
        "scope": scope,
        "manifest": manifest,
        "line": line,
        "pinned": pinned,
    }


def _line_of(text: str, needle: str) -> int | None:
    idx = text.find(needle)
    return text.count("\n", 0, idx) + 1 if idx >= 0 else None


def _pep508(raw: str) -> tuple[str, str | None]:
    m = _REQ.match(raw)
    return (m.group(1), m.group(3)) if m else (raw.strip(), None)


def analyze_manifest(path: str, text: str) -> dict[str, Any] | None:
    name = posixpath.basename(path).lower()
    try:
        if name == "pyproject.toml":
            return _pyproject(path, text)
        if name.startswith("requirements") and name.endswith(".txt"):
            return _requirements(path, text)
        if name == "pipfile":
            return _pipfile(path, text)
        if name == "package.json":
            return _package_json(path, text)
        if name == "package-lock.json":
            return _package_lock(path, text)
        if name == "cargo.toml":
            return _cargo(path, text)
        if name == "cargo.lock":
            return _lock_packages(path, text, "cargo")
        if name == "poetry.lock":
            return _lock_packages(path, text, "pypi")
        if name == "go.mod":
            return _go_mod(path, text)
        if name == "pom.xml":
            return _pom(path, text)
        if name in ("build.gradle", "build.gradle.kts"):
            return _gradle(path, text)
        if name.endswith(".csproj"):
            return _csproj(path, text)
        if name == "setup.py":
            return {
                "manifest": path,
                "ecosystem": "pypi",
                "kind": "dynamic",
                "dependencies": [],
                "note": "setup.py is executable code and is never run; its dependencies are not extracted",
                "support": "unsupported",
            }
    except (ValueError, tomllib.TOMLDecodeError, ET.ParseError, KeyError, TypeError, AttributeError) as exc:
        return {
            "manifest": path,
            "ecosystem": None,
            "kind": "invalid",
            "dependencies": [],
            "error": f"{type(exc).__name__}: manifest could not be parsed",
            "support": "failed",
        }
    return None


def _pyproject(path: str, text: str) -> dict[str, Any]:
    data = tomllib.loads(text)
    deps = []
    project = data.get("project", {})
    for raw in project.get("dependencies", []) or []:
        n, spec = _pep508(raw)
        deps.append(_dep("pypi", n, spec, "runtime", path, _line_of(text, raw)))
    for group, items in (project.get("optional-dependencies") or {}).items():
        for raw in items:
            n, spec = _pep508(raw)
            deps.append(_dep("pypi", n, spec, f"optional:{group}", path, _line_of(text, raw)))
    poetry = data.get("tool", {}).get("poetry", {})
    for section, scope in (("dependencies", "runtime"), ("dev-dependencies", "development")):
        for n, spec in (poetry.get(section) or {}).items():
            if n.lower() != "python":
                deps.append(
                    _dep(
                        "pypi",
                        n,
                        spec if isinstance(spec, str) else (spec or {}).get("version"),
                        scope,
                        path,
                        _line_of(text, n),
                    )
                )
    for group, body in (poetry.get("group") or {}).items():
        for n, spec in (body.get("dependencies") or {}).items():
            deps.append(
                _dep(
                    "pypi",
                    n,
                    spec if isinstance(spec, str) else (spec or {}).get("version"),
                    f"group:{group}",
                    path,
                    _line_of(text, n),
                )
            )
    scripts = sorted((project.get("scripts") or {}).items())
    return {
        "manifest": path,
        "ecosystem": "pypi",
        "kind": "manifest",
        "dependencies": deps,
        "package": project.get("name") or poetry.get("name"),
        "entry_points": [f"{k} = {v}" for k, v in scripts],
        "support": "full",
    }


def _requirements(path: str, text: str) -> dict[str, Any]:
    deps = []
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.split("#", 1)[0].strip()
        if not stripped or stripped.startswith(("-", "git+", "http://", "https://")):
            continue
        n, spec = _pep508(stripped)
        deps.append(_dep("pypi", n, spec, "runtime", path, i))
    return {"manifest": path, "ecosystem": "pypi", "kind": "manifest", "dependencies": deps, "support": "full"}


def _pipfile(path: str, text: str) -> dict[str, Any]:
    data = tomllib.loads(text)
    deps = []
    for section, scope in (("packages", "runtime"), ("dev-packages", "development")):
        for n, spec in (data.get(section) or {}).items():
            deps.append(
                _dep("pypi", n, spec if isinstance(spec, str) and spec != "*" else None, scope, path, _line_of(text, n))
            )
    return {"manifest": path, "ecosystem": "pypi", "kind": "manifest", "dependencies": deps, "support": "full"}


def _package_json(path: str, text: str) -> dict[str, Any]:
    data = json.loads(text)
    deps = []
    for section, scope in (
        ("dependencies", "runtime"),
        ("devDependencies", "development"),
        ("peerDependencies", "peer"),
        ("optionalDependencies", "optional"),
    ):
        for n, spec in sorted((data.get(section) or {}).items()):
            deps.append(_dep("npm", n, str(spec), scope, path, _line_of(text, f'"{n}"')))
    scripts = sorted((data.get("scripts") or {}).keys())
    return {
        "manifest": path,
        "ecosystem": "npm",
        "kind": "manifest",
        "dependencies": deps,
        "package": data.get("name"),
        "entry_points": [f"main: {data['main']}"] if data.get("main") else [],
        "scripts_declared": scripts[:50],
        "note": "declared scripts are listed, never executed",
        "support": "full",
    }


def _package_lock(path: str, text: str) -> dict[str, Any]:
    data = json.loads(text)
    packages = data.get("packages") or {}
    resolved = sum(1 for k in packages if k.startswith("node_modules/"))
    return {
        "manifest": path,
        "ecosystem": "npm",
        "kind": "lockfile",
        "dependencies": [],
        "lockfile_version": data.get("lockfileVersion"),
        "resolved_packages": resolved,
        "support": "summary",
    }


def _lock_packages(path: str, text: str, ecosystem: str) -> dict[str, Any]:
    data = tomllib.loads(text)
    return {
        "manifest": path,
        "ecosystem": ecosystem,
        "kind": "lockfile",
        "dependencies": [],
        "resolved_packages": len(data.get("package", [])),
        "support": "summary",
    }


def _cargo(path: str, text: str) -> dict[str, Any]:
    data = tomllib.loads(text)
    deps = []
    for section, scope in (
        ("dependencies", "runtime"),
        ("dev-dependencies", "development"),
        ("build-dependencies", "build"),
    ):
        for n, spec in (data.get(section) or {}).items():
            version = spec if isinstance(spec, str) else (spec or {}).get("version")
            deps.append(_dep("cargo", n, version, scope, path, _line_of(text, n)))
    return {
        "manifest": path,
        "ecosystem": "cargo",
        "kind": "manifest",
        "dependencies": deps,
        "package": (data.get("package") or {}).get("name"),
        "support": "full",
    }


def _go_mod(path: str, text: str) -> dict[str, Any]:
    module = re.search(r"^module\s+(\S+)", text, re.MULTILINE)
    deps = [
        _dep(
            "go",
            m.group(1),
            m.group(2),
            "indirect" if m.group(3) else "runtime",
            path,
            text.count("\n", 0, m.start()) + 1,
        )
        for m in _GO_REQ.finditer(text)
    ]
    return {
        "manifest": path,
        "ecosystem": "go",
        "kind": "manifest",
        "dependencies": deps,
        "package": module.group(1) if module else None,
        "support": "full",
    }


def _safe_xml(text: str) -> ET.Element:
    # Refuse DTDs/entities outright (XXE / entity expansion), even though expat limits amplification.
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.IGNORECASE):
        raise ValueError("XML with DOCTYPE/ENTITY declarations is not parsed")
    return ET.fromstring(text)


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _pom(path: str, text: str) -> dict[str, Any]:
    root = _safe_xml(text)
    deps = []
    for el in root.iter():
        if _strip_ns(el.tag) != "dependency":
            continue
        fields = {_strip_ns(c.tag): (c.text or "").strip() for c in el}
        if "groupId" in fields and "artifactId" in fields:
            name = f"{fields['groupId']}:{fields['artifactId']}"
            deps.append(
                _dep(
                    "maven",
                    name,
                    fields.get("version"),
                    fields.get("scope") or "compile",
                    path,
                    _line_of(text, fields["artifactId"]),
                )
            )
    return {"manifest": path, "ecosystem": "maven", "kind": "manifest", "dependencies": deps, "support": "full"}


def _gradle(path: str, text: str) -> dict[str, Any]:
    deps = [
        _dep("maven", f"{m.group(2)}:{m.group(3)}", m.group(4), m.group(1), path, text.count("\n", 0, m.start()) + 1)
        for m in _GRADLE.finditer(text)
    ]
    return {
        "manifest": path,
        "ecosystem": "maven",
        "kind": "manifest",
        "dependencies": deps,
        "note": "Gradle scripts are code; string-literal dependencies only (heuristic)",
        "support": "heuristic",
    }


def _csproj(path: str, text: str) -> dict[str, Any]:
    root = _safe_xml(text)
    deps = []
    for el in root.iter():
        if _strip_ns(el.tag) == "PackageReference" and el.get("Include"):
            name = el.get("Include", "")
            deps.append(_dep("nuget", name, el.get("Version"), "runtime", path, _line_of(text, name)))
    return {"manifest": path, "ecosystem": "nuget", "kind": "manifest", "dependencies": deps, "support": "full"}
