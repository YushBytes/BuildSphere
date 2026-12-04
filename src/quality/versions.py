"""
Version ordering for advisory matching (Phase 7). Deliberately strict: a
version that does not parse under its ecosystem's scheme is UNKNOWN, never
guessed. Supported: PEP 440 (PyPI), SemVer 2.0 (npm, crates.io, Go modules),
and purely numeric dotted versions for Maven and NuGet.
"""

import re
from typing import Any

_PEP440 = re.compile(
    r"^v?(?:(?P<epoch>\d+)!)?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-_.]?(?P<pre_l>alpha|beta|preview|pre|rc|a|b|c)[-_.]?(?P<pre_n>\d+)?)?"
    r"(?P<post>-(?P<post_n1>\d+)|[-_.]?(?:post|rev|r)[-_.]?(?P<post_n2>\d+)?)?"
    r"(?P<dev>[-_.]?dev[-_.]?(?P<dev_n>\d+)?)?"
    r"(?:\+[a-z0-9]+(?:[-_.][a-z0-9]+)*)?$",
    re.IGNORECASE,
)
_SEMVER = re.compile(
    r"^v?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_NUMERIC = re.compile(r"^\d+(?:\.\d+)*$")
_PRE_RANK = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "c": 2, "rc": 2, "pre": 2, "preview": 2}

SCHEMES = {
    "PyPI": "pep440",
    "npm": "semver",
    "crates.io": "semver",
    "Go": "semver",
    "Maven": "numeric",
    "NuGet": "numeric",
}


def pep440_key(v: str) -> tuple[Any, ...] | None:
    m = _PEP440.match(v.strip())
    if not m:
        return None
    release = [int(x) for x in m.group("release").split(".")]
    while len(release) > 1 and release[-1] == 0:
        release.pop()
    has_post, has_dev = m.group("post") is not None, m.group("dev") is not None
    if m.group("pre_l"):
        pre_key: tuple[int, ...] = (0, _PRE_RANK[m.group("pre_l").lower()], int(m.group("pre_n") or 0))
    elif has_dev and not has_post:
        pre_key = (-1,)  # 1.0.dev1 sorts before 1.0a1
    else:
        pre_key = (1,)
    post_key = int(m.group("post_n1") or m.group("post_n2") or 0) if has_post else -1
    dev_key: float = int(m.group("dev_n") or 0) if has_dev else float("inf")
    return (int(m.group("epoch") or 0), tuple(release), pre_key, post_key, dev_key)


def semver_key(v: str) -> tuple[Any, ...] | None:
    m = _SEMVER.match(v.strip())
    if not m:
        return None
    pre = m.group("pre")
    if pre is None:
        pre_key: tuple[Any, ...] = (1,)
    else:
        pre_key = (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")))
    return (int(m.group("major")), int(m.group("minor")), int(m.group("patch")), pre_key)


def numeric_key(v: str) -> tuple[int, ...] | None:
    if not _NUMERIC.match(v.strip()):
        return None
    parts = [int(x) for x in v.strip().split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def key(ecosystem: str, version: str) -> tuple[Any, ...] | None:
    scheme = SCHEMES.get(ecosystem)
    if scheme == "pep440":
        return pep440_key(version)
    if scheme == "semver":
        return semver_key(version)
    if scheme == "numeric":
        return numeric_key(version)
    return None


def affected(ecosystem: str, version: str, entry: dict[str, Any]) -> bool | None:
    """
    OSV `affected` evaluation for one package entry: True / False, or None when
    the version or a range bound cannot be ordered (the result is then UNKNOWN).
    """
    if version in (entry.get("versions") or []):
        return True
    vkey = key(ecosystem, version)
    if vkey is None:
        return None
    unknown = False
    for rng in entry.get("ranges") or []:
        if rng.get("type") not in ("ECOSYSTEM", "SEMVER"):
            continue  # GIT ranges need commit history: not evaluated
        events: list[tuple[tuple[Any, ...] | None, str, str]] = []
        for ev in rng.get("events") or []:
            for kind in ("introduced", "fixed", "last_affected", "limit"):
                if kind in ev:
                    raw = str(ev[kind])
                    events.append((None if raw == "0" else key(ecosystem, raw), kind, raw))
        if any(k is None and raw != "0" for k, _, raw in events):
            unknown = True
            continue
        state = False
        # OSV: evaluate in version order; "0" sorts first.
        for k, kind, _ in sorted(events, key=lambda e: (e[0] is not None, e[0] or ())):
            if kind == "introduced" and (k is None or vkey >= k):
                state = True
            elif kind == "fixed" and k is not None and vkey >= k:
                state = False
            elif kind == "last_affected" and k is not None and vkey > k:
                state = False
            elif kind == "limit" and k is not None and vkey >= k:
                state = False
        if state:
            return True
    return None if unknown else False
