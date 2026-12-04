"""
Static application security testing (Phase 7): deterministic rules over the
verification input. Nothing is executed.

Python is analyzed with the AST (Phase 5 signals are reused and extended):
a match is a STATIC INDICATOR, i.e. the construct exists at that line; data
flow and exploitability are not established. JavaScript/TypeScript and
configuration files use pattern rules: HEURISTIC findings. No finding here is
presented as a confirmed vulnerability, and this is not complete coverage.
"""

import ast
import posixpath
import re
from collections.abc import Callable
from typing import Any

from src.project_intel import analyzers

from .contracts import finding

CHECK = "sast"
RULESET_VERSION = "sast-1"

# rule: (severity, confidence, title, recommendation)
RULES: dict[str, tuple[str, str, str, str]] = {
    "dynamic_execution": (
        "high",
        "high",
        "Dynamic code execution",
        "Never pass externally influenced data to eval/exec/Function.",
    ),
    "unsafe_deserialization": (
        "high",
        "medium",
        "Potentially unsafe deserialization",
        "Do not deserialize untrusted data with pickle/marshal/yaml.load; use safe formats.",
    ),
    "shell_execution": (
        "medium",
        "medium",
        "Shell command execution",
        "Use argument lists without a shell; validate anything interpolated.",
    ),
    "sql_string_construction": ("medium", "medium", "SQL built with string formatting", "Use parameterized queries."),
    "tls_verification_disabled": (
        "medium",
        "high",
        "TLS certificate verification disabled",
        "Keep verification on; use a custom CA bundle if needed.",
    ),
    "weak_tls_protocol": (
        "medium",
        "high",
        "Weak TLS/SSL protocol or unverified context",
        "Require TLS 1.2+ and verified certificates.",
    ),
    "weak_hash": (
        "low",
        "medium",
        "Weak hash algorithm (MD5/SHA-1)",
        "Use SHA-256+ for integrity, and a password hash (argon2/bcrypt/scrypt) for passwords.",
    ),
    "insecure_random": (
        "medium",
        "low",
        "Non-cryptographic randomness for a security value",
        "Use the `secrets` module (or crypto.randomBytes) for tokens and keys.",
    ),
    "insecure_temp_file": (
        "medium",
        "high",
        "Insecure temporary file (mktemp)",
        "Use tempfile.mkstemp/NamedTemporaryFile.",
    ),
    "jwt_verification_disabled": (
        "high",
        "high",
        "JWT signature verification disabled",
        "Always verify signatures and pin the accepted algorithms.",
    ),
    "cors_wildcard_credentials": (
        "high",
        "high",
        "CORS allows any origin with credentials",
        "List trusted origins explicitly when credentials are allowed.",
    ),
    "cors_wildcard": ("low", "high", "CORS allows any origin", "Restrict origins unless the API is public."),
    "insecure_cookie": (
        "medium",
        "medium",
        "Cookie set without Secure/HttpOnly",
        "Set secure=True, httponly=True and an appropriate samesite on session cookies.",
    ),
    "debug_enabled": (
        "medium",
        "medium",
        "Debug mode enabled in source",
        "Make debug mode environment-driven and off by default in production.",
    ),
    "path_traversal_indicator": (
        "medium",
        "low",
        "File path built from request data",
        "Normalize and confine paths to an allowed directory.",
    ),
    "dangerous_file_permissions": (
        "medium",
        "high",
        "World-writable file permissions",
        "Use the narrowest permissions needed.",
    ),
    "unauthenticated_mutating_route": (
        "low",
        "low",
        "State-changing route without a detected auth dependency",
        "Confirm the route is protected (auth may be applied elsewhere).",
    ),
    "insecure_package_index": (
        "medium",
        "high",
        "Dependency index over plain HTTP or a trusted-host bypass",
        "Use HTTPS package indexes and verified hosts only.",
    ),
    "html_injection_sink": (
        "medium",
        "low",
        "HTML injection sink",
        "Avoid innerHTML/dangerouslySetInnerHTML with untrusted data; sanitize.",
    ),
}
_PHASE5 = (
    "dynamic_execution",
    "unsafe_deserialization",
    "shell_execution",
    "sql_string_construction",
    "tls_verification_disabled",
)
_SECURITY_NAME = re.compile(r"token|secret|password|passwd|nonce|salt|otp|api_?key|session", re.I)
_REQUEST_NAME = re.compile(r"request|req\b|params|query|form|args|filename|user_input|path_param", re.I)


def _dotted(node: ast.AST) -> str:
    return analyzers._dotted(node)


def _kw(call: ast.Call, name: str) -> ast.AST | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _const(node: ast.AST | None) -> Any:
    return node.value if isinstance(node, ast.Constant) else None


def _names_in(node: ast.AST) -> str:
    return (
        " ".join(n.id for n in ast.walk(node) if isinstance(n, ast.Name))
        + " "
        + " ".join(n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute))
    )


def _python_rules(path: str, tree: ast.Module, emit: Callable[[str, int, str, str], None]) -> None:
    settings_like = posixpath.basename(path).lower() in ("settings.py", "config.py", "production.py", "prod.py")
    assigned_to: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            assigned_to[id(node.value)] = " ".join(_names_in(t) for t in node.targets)
        if isinstance(node, ast.Assign) and settings_like and node in tree.body:
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "DEBUG" and _const(node.value) is True:
                    emit("debug_enabled", node.lineno, "DEBUG = True in a settings module", "static_indicator")
        if isinstance(node, ast.Attribute) and node.attr in (
            "PROTOCOL_SSLv2",
            "PROTOCOL_SSLv3",
            "PROTOCOL_TLSv1",
            "PROTOCOL_TLSv1_1",
            "CERT_NONE",
        ):
            emit("weak_tls_protocol", node.lineno, f"ssl.{node.attr}", "static_indicator")
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        short = name.rsplit(".", 1)[-1]
        if name in ("hashlib.md5", "hashlib.sha1") or (
            name == "hashlib.new" and str(_const(node.args[0]) if node.args else "").lower() in ("md5", "sha1")
        ):
            if _const(_kw(node, "usedforsecurity")) is not False:
                emit("weak_hash", node.lineno, f"{name}()", "static_indicator")
        elif name in (
            "random.random",
            "random.randint",
            "random.choice",
            "random.choices",
            "random.getrandbits",
            "random.randrange",
        ) and _SECURITY_NAME.search(assigned_to.get(id(node), "")):
            emit("insecure_random", node.lineno, f"{name}() assigned to a security-looking name", "heuristic")
        elif name == "tempfile.mktemp":
            emit("insecure_temp_file", node.lineno, "tempfile.mktemp()", "static_indicator")
        elif name in ("ssl._create_unverified_context",):
            emit("weak_tls_protocol", node.lineno, f"{name}()", "static_indicator")
        elif name.endswith("jwt.decode") or name == "decode" and "jwt" in path.lower():
            options = _kw(node, "options")
            no_verify = _const(_kw(node, "verify")) is False
            if isinstance(options, ast.Dict):
                for k, v in zip(options.keys, options.values, strict=False):
                    if _const(k) == "verify_signature" and _const(v) is False:
                        no_verify = True
            algs = _kw(node, "algorithms")
            if isinstance(algs, (ast.List, ast.Tuple)) and any(str(_const(e)).lower() == "none" for e in algs.elts):
                no_verify = True
            if no_verify:
                emit(
                    "jwt_verification_disabled",
                    node.lineno,
                    "jwt.decode without signature verification",
                    "static_indicator",
                )
        elif short == "add_middleware" and node.args and _dotted(node.args[0]).endswith("CORSMiddleware"):
            origins = _kw(node, "allow_origins")
            wildcard = isinstance(origins, (ast.List, ast.Tuple)) and any(_const(e) == "*" for e in origins.elts)
            regex_any = _const(_kw(node, "allow_origin_regex")) in (".*", "^.*$")
            if wildcard or regex_any:
                if _const(_kw(node, "allow_credentials")) is True:
                    emit(
                        "cors_wildcard_credentials",
                        node.lineno,
                        "CORSMiddleware(* origins, credentials)",
                        "static_indicator",
                    )
                else:
                    emit("cors_wildcard", node.lineno, "CORSMiddleware(* origins)", "static_indicator")
        elif short == "set_cookie":
            if _const(_kw(node, "secure")) is not True or _const(_kw(node, "httponly")) is not True:
                emit(
                    "insecure_cookie",
                    node.lineno,
                    "set_cookie() without secure=True and httponly=True",
                    "static_indicator",
                )
        elif short == "run" and _const(_kw(node, "debug")) is True:
            emit("debug_enabled", node.lineno, f"{name}(debug=True)", "static_indicator")
        elif name in ("os.chmod",) and len(node.args) > 1 and isinstance(_const(node.args[1]), int):
            if _const(node.args[1]) & 0o002:
                emit(
                    "dangerous_file_permissions",
                    node.lineno,
                    f"os.chmod(..., {oct(_const(node.args[1]))})",
                    "static_indicator",
                )
        elif name in ("open", "send_file", "FileResponse", "os.path.join") and node.args:
            arg = node.args[-1] if name == "os.path.join" else node.args[0]
            if isinstance(
                arg, (ast.JoinedStr, ast.BinOp, ast.Subscript, ast.Attribute, ast.Call)
            ) and _REQUEST_NAME.search(_names_in(arg)):
                emit(
                    "path_traversal_indicator",
                    node.lineno,
                    f"{name}() with a path derived from request data",
                    "heuristic",
                )


_JS_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "shell_execution",
        re.compile(r"\b(?:child_process\.)?exec(?:Sync)?\s*\(\s*(?:`[^`]*\$\{|[^)\n]*\+)"),
        "exec() with an interpolated command",
    ),
    ("html_injection_sink", re.compile(r"\.innerHTML\s*=(?!=)|dangerouslySetInnerHTML"), "HTML injection sink"),
    (
        "tls_verification_disabled",
        re.compile(r"rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED"),
        "TLS verification disabled",
    ),
    (
        "cors_wildcard_credentials",
        re.compile(r"origin\s*:\s*(?:['\"]\*['\"]|true)[^}\n]*credentials\s*:\s*true"),
        "CORS any origin with credentials",
    ),
    ("weak_hash", re.compile(r"createHash\(\s*['\"](?:md5|sha1)['\"]"), "createHash(md5|sha1)"),
    (
        "insecure_random",
        re.compile(r"(?i)(?:token|secret|password|nonce|session)\w*\s*=\s*[^;\n]*Math\.random\("),
        "Math.random() for a security value",
    ),
    ("jwt_verification_disabled", re.compile(r"algorithms\s*:\s*\[\s*['\"]none['\"]"), "JWT 'none' algorithm"),
]
_CONFIG_RULES: list[tuple[str, re.Pattern[str], str, Callable[[str], bool]]] = [
    (
        "insecure_package_index",
        re.compile(r"(?:--(?:extra-)?index-url|index-url|registry)\s*[= ]\s*http://"),
        "package index over plain HTTP",
        lambda p: True,
    ),
    (
        "insecure_package_index",
        re.compile(r"--trusted-host\b|^\s*trusted-host\s*="),
        "pip trusted-host bypass",
        lambda p: True,
    ),
    (
        "weak_tls_protocol",
        re.compile(r"ssl_protocols[^;\n]*\bTLSv1(?:\.1)?\b(?!\.[23])"),
        "nginx allows TLS 1.0/1.1",
        lambda p: p.endswith(".conf"),
    ),
    (
        "debug_enabled",
        re.compile(r"^\s*(?:DEBUG|FLASK_DEBUG|APP_DEBUG)\s*[:=]\s*['\"]?(?:true|1|yes)['\"]?\s*$", re.I | re.M),
        "debug flag enabled in configuration",
        lambda p: "prod" in p.lower(),
    ),
]


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def scan(view: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    counts = {"python": 0, "javascript": 0, "config": 0, "parse_failures": 0}
    by_path = view.by_path()

    def add(path: str, rule: str, line: int, detail: str, kind: str) -> None:
        severity, confidence, title, recommendation = RULES[rule]
        if kind == "heuristic" and confidence == "high":
            confidence = "medium"
        findings.append(
            finding(
                check_id=CHECK,
                rule=f"sast.{rule}",
                category="security",
                severity=severity,
                confidence=confidence,
                kind=kind,
                title=title,
                description=f"{detail}. This is a {kind.replace('_', ' ')}: the construct is present; whether it "
                "is exploitable was not established. Investigate before treating it as a vulnerability.",
                path=path,
                line_start=line,
                recommendation=recommendation,
                evidence={"ruleset": RULESET_VERSION, "detail": detail[:300]},
                extra=detail[:80],
            )
        )

    for path, text in sorted(view.texts.items()):
        f = by_path.get(path)
        language = f.language if f else ""
        if f is not None and f.category in ("generated", "static_asset"):
            continue
        if language == "python":
            counts["python"] += 1
            result = analyzers.analyze_file(path, "python", text)
            for s in result["signals"]:
                if s["rule"] in _PHASE5:
                    add(path, s["rule"], s["line"], s["detail"], "static_indicator")
            if result["error"]:
                counts["parse_failures"] += 1
                continue
            try:
                tree = ast.parse(text, filename=path)
            except (SyntaxError, ValueError):
                counts["parse_failures"] += 1
                continue

            def emit(rule: str, line: int, detail: str, kind: str, p: str = path) -> None:
                add(p, rule, line, detail, kind)

            _python_rules(path, tree, emit)
            for route in result["routes"]:
                if route.get("method") in ("POST", "PUT", "PATCH", "DELETE") and not route.get("auth"):
                    add(
                        path,
                        "unauthenticated_mutating_route",
                        route["line_start"],
                        f"{route['method']} {route['path']} has no detected auth dependency",
                        "heuristic",
                    )
        elif language in ("javascript", "typescript"):
            counts["javascript"] += 1
            for s in analyzers.analyze_file(path, language, text)["signals"]:
                if s["rule"] == "dynamic_execution":
                    add(path, "dynamic_execution", s["line"], s["detail"], "heuristic")
            for rule, pattern, detail in _JS_RULES:
                for m in pattern.finditer(text):
                    add(path, rule, _line_of(text, m.start()), detail, "heuristic")
        name = posixpath.basename(path).lower()
        if (
            language in ("requirements", "ini", "toml", "yaml", "nginx", "unknown", "text")
            or name in (".npmrc", "pip.conf", "pip.ini", ".env.example")
            or name.endswith(".conf")
        ):
            counts["config"] += 1
            for rule, pattern, detail, applies in _CONFIG_RULES:
                if not applies(path):
                    continue
                for m in pattern.finditer(text):
                    add(path, rule, _line_of(text, m.start()), detail, "static_indicator")
    unique = {f["fingerprint"]: f for f in findings}
    return sorted(unique.values(), key=lambda f: (f["path"] or "", f["line_start"] or 0, f["rule"])), {
        **counts,
        "ruleset": RULESET_VERSION,
        "coverage": "Python: AST rules (static indicators). JavaScript/TypeScript and configuration: pattern rules "
        "(heuristics). Other languages: not analyzed.",
    }
