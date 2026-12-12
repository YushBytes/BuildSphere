"""Conservative local module lookup. Ambiguity stays unresolved; no filesystem or network lookup."""

import json
import posixpath
from typing import Any

EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")


def aliases(configs: dict[str, str], source: str) -> dict[str, list[str]]:
    candidates = [
        path for path in configs if not posixpath.dirname(path) or source.startswith(posixpath.dirname(path) + "/")
    ]
    if not candidates:
        return {}
    path = max(candidates, key=lambda value: (value.count("/"), value.startswith("tsconfig")))
    try:
        data = json.loads(configs[path])
        options = data.get("compilerOptions", {})
        base_url = options.get("baseUrl", ".")
        if not isinstance(base_url, str) or len(base_url) > 500:
            return {}
        base = posixpath.normpath(posixpath.join(posixpath.dirname(path), base_url))
        output = {}
        for pattern, replacements in list(options.get("paths", {}).items())[:32]:
            if (
                not isinstance(pattern, str)
                or len(pattern) > 200
                or pattern.count("*") > 1
                or not isinstance(replacements, list)
            ):
                continue
            output[pattern] = [
                posixpath.normpath(posixpath.join(base, value))
                for value in replacements[:8]
                if isinstance(value, str) and len(value) <= 500 and value.count("*") <= 1
            ]
        return output
    except (ValueError, AttributeError, TypeError):
        return {}


def resolve(imp: dict[str, Any], file: dict[str, Any], paths: set[str]) -> tuple[str | None, str]:
    bases = []
    if imp.get("relative"):
        bases.append(imp["module"])
    else:
        raw = imp.get("raw", imp["module"])
        for pattern, replacements in file.get("module_aliases", {}).items():
            if "*" in pattern:
                before, after = pattern.split("*")
                if not raw.startswith(before) or (after and not raw.endswith(after)):
                    continue
                middle = raw[len(before) : len(raw) - len(after) if after else None]
                bases.extend(replacement.replace("*", middle) for replacement in replacements)
            elif pattern == raw:
                bases.extend(replacements)
    targets = set()
    for base in bases:
        base = posixpath.normpath(base)
        if base.startswith(("../", "/")) or base == "..":
            continue
        if base in paths:
            targets.add(base)
            continue
        suffix = posixpath.splitext(base)[1]
        if suffix in {".js", ".jsx", ".mjs", ".cjs"}:
            mapping = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}
            targets.update(
                base[: -len(suffix)] + extension
                for extension in mapping[suffix]
                if base[: -len(suffix)] + extension in paths
            )
        elif not suffix:
            targets.update(
                base + extension
                for extension in (*EXTENSIONS, *("/index" + ext for ext in EXTENSIONS))
                if base + extension in paths
            )
    return (
        (next(iter(targets)), "resolved")
        if len(targets) == 1
        else (None, "ambiguous" if targets else "unresolved_internal" if bases else "external_or_unmapped")
    )
