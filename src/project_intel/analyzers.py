"""
Static analyzers (Phase 5). Parsing only: repository code is NEVER imported,
executed, built or installed. Python uses the standard-library `ast` parser
(`ast.parse` does not run code). JavaScript/TypeScript use conservative
regular expressions and are labelled `heuristic` everywhere: they are not
equivalent to a real parser. Other languages are inventoried only.

Every extracted item carries its line range so that downstream evidence
always points to real source locations.
"""

import ast
import hashlib
import posixpath
import re
from typing import Any

ANALYZER_VERSION = "pi-1.0"
SUPPORT = {"python": "full", "javascript": "heuristic", "typescript": "heuristic", "sql": "heuristic"}
HTTP_METHODS = ("get", "post", "put", "patch", "delete", "options", "head")
_AUTH_HINT = re.compile(r"auth|user|admin|token|security|permission|current|principal|login|scope", re.IGNORECASE)


def module_name(path: str) -> str:
    stem = path[:-3] if path.endswith(".py") else path
    if stem.endswith("/__init__"):
        stem = stem[: -len("/__init__")]
    return stem.replace("/", ".")


def analyze_file(path: str, language: str, text: str) -> dict[str, Any]:
    base: dict[str, Any] = {
        "path": path,
        "language": language,
        "support": SUPPORT.get(language, "inventory_only"),
        "lines": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
        "symbols": [],
        "imports": [],
        "calls": [],
        "routes": [],
        "models": [],
        "migration": None,
        "signals": [],
        "entrypoints": [],
        "error": None,
    }
    if language == "python":
        return _python(path, text, base)
    if language in ("javascript", "typescript"):
        return _javascript(path, text, base)
    if language == "sql":
        return _sql(text, base)
    return base


# ── Python ──────────────────────────────────────────────────────────────────


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else node.attr
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    return ""


def _const_str(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _kw(call: ast.Call, name: str) -> ast.AST | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _end(node: ast.AST) -> int:
    return int(getattr(node, "end_lineno", None) or getattr(node, "lineno", 0) or 0)


def _resolve_relative(path: str, module: str | None, level: int) -> str:
    package = module_name(path)
    if not path.endswith("/__init__.py") and path != "__init__.py":
        package = package.rsplit(".", 1)[0] if "." in package else ""
    parts = package.split(".") if package else []
    base_parts = parts[: len(parts) - (level - 1)] if level > 1 else parts
    return ".".join([*base_parts, *([module] if module else [])])


def _signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        args = ast.unparse(fn.args)
        returns = f" -> {ast.unparse(fn.returns)}" if fn.returns else ""
        return f"({args}){returns}"[:300]
    except Exception:  # noqa: BLE001 — unparse is best-effort display text
        return "(…)"


def _python(path: str, text: str, out: dict[str, Any]) -> dict[str, Any]:
    out["module"] = module_name(path)
    try:
        tree = ast.parse(text, filename=path)
    except (SyntaxError, ValueError) as exc:
        out["error"] = f"syntax_error: line {getattr(exc, 'lineno', '?')}"
        out["support"] = "failed"
        return out
    imports = [m for n in ast.walk(tree) if isinstance(n, ast.Import) for m in [a.name for a in n.names]]
    imports += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    framework = (
        "fastapi"
        if any(i.startswith("fastapi") for i in imports)
        else "flask"
        if any(i.startswith("flask") for i in imports)
        else None
    )
    prefixes: dict[str, str] = {}

    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                out["imports"].append(
                    {"module": alias.name, "names": [], "alias": alias.asname, "line": node.lineno, "relative": False}
                )
        elif isinstance(node, ast.ImportFrom):
            target = _resolve_relative(path, node.module, node.level) if node.level else (node.module or "")
            out["imports"].append(
                {
                    "module": target,
                    "names": [a.name for a in node.names][:50],
                    "line": node.lineno,
                    "relative": bool(node.level),
                }
            )
        elif (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            ctor = _dotted(node.value.func).rsplit(".", 1)[-1]
            var = node.targets[0].id
            if ctor in ("APIRouter", "FastAPI"):
                prefixes[var] = _const_str(_kw(node.value, "prefix")) or ""
                if ctor == "FastAPI":
                    out["entrypoints"].append({"kind": "asgi_app", "name": var, "line": node.lineno})
            elif ctor == "Blueprint":
                prefixes[var] = _const_str(_kw(node.value, "url_prefix")) or ""
            elif ctor == "Flask":
                prefixes[var] = ""
                out["entrypoints"].append({"kind": "wsgi_app", "name": var, "line": node.lineno})
        elif isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and _dotted(node.test.left) == "__name__":
            out["entrypoints"].append({"kind": "main_guard", "name": "__main__", "line": node.lineno})
        elif (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "DEBUG" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and node.value.value is True
        ):
            out["signals"].append({"rule": "debug_enabled", "line": node.lineno, "detail": "DEBUG = True"})

    _alembic(tree, out)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _function(path, node, None, framework, prefixes, out)
        elif isinstance(node, ast.ClassDef):
            _class(node, framework, prefixes, out, path)
    if posixpath.basename(path) == "urls.py":
        _django_urls(tree, out)
    _python_signals(tree, out)
    return out


def _function(
    path: str,
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    cls: str | None,
    framework: str | None,
    prefixes: dict[str, str],
    out: dict[str, Any],
) -> None:
    qual = f"{cls}.{fn.name}" if cls else fn.name
    decorators = [_dotted(d) for d in fn.decorator_list]
    out["symbols"].append(
        {
            "kind": "method" if cls else "function",
            "name": fn.name,
            "qualname": qual,
            "line_start": fn.lineno,
            "line_end": _end(fn),
            "decorators": decorators[:10],
            "signature": _signature(fn),
            "async": isinstance(fn, ast.AsyncFunctionDef),
            "body_hash": _body_hash(fn),
        }
    )
    if _end(fn) - fn.lineno > 100:
        out["signals"].append(
            {"rule": "large_function", "line": fn.lineno, "detail": f"{qual} spans {_end(fn) - fn.lineno + 1} lines"}
        )
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            callee = _dotted(node.func)
            if callee:
                out["calls"].append({"caller": qual, "callee": callee[:200], "line": node.lineno})
    for dec in fn.decorator_list:
        if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
            continue
        owner, attr = _dotted(dec.func.value), dec.func.attr
        route_path = _const_str(dec.args[0]) if dec.args else _const_str(_kw(dec, "path"))
        if route_path is None:
            continue
        methods: list[str] = []
        if attr in HTTP_METHODS:
            methods = [attr.upper()]
        elif attr in ("route", "api_route"):
            raw = _kw(dec, "methods")
            methods = [
                m.value.upper()
                for m in getattr(raw, "elts", [])
                if isinstance(m, ast.Constant) and isinstance(m.value, str)
            ] or ["GET"]
        else:
            continue
        prefix = prefixes.get(owner, "")
        auth = [
            _dotted(d.args[0])
            for d in getattr(_kw(dec, "dependencies"), "elts", [])
            if isinstance(d, ast.Call) and d.args
        ]
        request_model = None
        for arg, default in _params_with_defaults(fn):
            if (
                isinstance(default, ast.Call)
                and _dotted(default.func).endswith(("Depends", "Security"))
                and default.args
            ):
                dep = _dotted(default.args[0])
                if _AUTH_HINT.search(dep) or _AUTH_HINT.search(arg.arg):
                    auth.append(dep)
            elif (
                request_model is None
                and arg.annotation is not None
                and isinstance(arg.annotation, ast.Name)
                and arg.annotation.id[:1].isupper()
                and methods[0] in ("POST", "PUT", "PATCH")
            ):
                request_model = arg.annotation.id
        response = _kw(dec, "response_model")
        out["routes"].append(
            {
                "method": methods[0] if len(methods) == 1 else "|".join(methods),
                "path": (prefix + route_path) or "/",
                "handler": qual,
                "line_start": fn.lineno,
                "line_end": _end(fn),
                "framework": framework or "unknown",
                "router": owner,
                "auth": sorted(set(a for a in auth if a))[:10],
                "request_model": request_model,
                "response_model": ast.unparse(response)[:120] if response is not None else None,
                "support": "full" if framework else "partial",
                "prefix_resolved": owner in prefixes,
            }
        )


def _body_hash(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Location-independent hash of a substantial function body, for exact-duplicate detection."""
    if _end(fn) - fn.lineno < 8:
        return None
    dumped = "".join(ast.dump(stmt, include_attributes=False) for stmt in fn.body)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()[:24]


def _params_with_defaults(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[ast.arg, ast.AST | None]]:
    positional = fn.args.posonlyargs + fn.args.args
    defaults: list[ast.AST | None] = [None] * (len(positional) - len(fn.args.defaults)) + list(fn.args.defaults)
    pairs = list(zip(positional, defaults, strict=False))
    pairs += list(zip(fn.args.kwonlyargs, fn.args.kw_defaults, strict=False))
    return pairs


def _class(node: ast.ClassDef, framework: str | None, prefixes: dict[str, str], out: dict[str, Any], path: str) -> None:
    bases = [_dotted(b) for b in node.bases]
    out["symbols"].append(
        {
            "kind": "class",
            "name": node.name,
            "qualname": node.name,
            "line_start": node.lineno,
            "line_end": _end(node),
            "decorators": [_dotted(d) for d in node.decorator_list][:10],
            "bases": bases[:10],
            "signature": None,
            "async": False,
        }
    )
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _function(path, item, node.name, framework, prefixes, out)
    table = None
    columns, fks, rels, indexes = [], [], [], []
    for item in node.body:
        targets: list[str] = []
        value: ast.AST | None = None
        if isinstance(item, ast.Assign):
            targets = [t.id for t in item.targets if isinstance(t, ast.Name)]
            value = item.value
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            targets, value = [item.target.id], item.value
        if not targets or value is None:
            continue
        name = targets[0]
        if name == "__tablename__":
            table = _const_str(value)
            continue
        if name == "__table_args__":
            for call in [n for n in ast.walk(value) if isinstance(n, ast.Call)]:
                if _dotted(call.func).endswith(("Index", "UniqueConstraint")):
                    indexes.append(
                        {
                            "kind": _dotted(call.func).rsplit(".", 1)[-1],
                            "name": _const_str(call.args[0]) if call.args else None,
                            "line": call.lineno,
                        }
                    )
            continue
        if not isinstance(value, ast.Call):
            continue
        ctor = _dotted(value.func).rsplit(".", 1)[-1]
        if ctor in ("Column", "mapped_column"):
            columns.append(
                {
                    "name": name,
                    "line": value.lineno,
                    "index": isinstance(_kw(value, "index"), ast.Constant)
                    and getattr(_kw(value, "index"), "value", False) is True,
                }
            )
            for fk in [
                n for n in ast.walk(value) if isinstance(n, ast.Call) and _dotted(n.func).endswith("ForeignKey")
            ]:
                target = _const_str(fk.args[0]) if fk.args else None
                if target and "." in target:
                    t_table, t_col = target.rsplit(".", 1)
                    fks.append({"column": name, "target_table": t_table, "target_column": t_col, "line": fk.lineno})
        elif ctor == "relationship":
            target = _const_str(value.args[0]) if value.args else (_dotted(value.args[0]) if value.args else None)
            rels.append({"name": name, "target": target, "line": value.lineno})
        elif ctor in ("ForeignKey", "OneToOneField", "ManyToManyField") and any(b.endswith("Model") for b in bases):
            target = (
                _const_str(value.args[0])
                if value.args and _const_str(value.args[0])
                else (_dotted(value.args[0]) if value.args else None)
            )
            rels.append({"name": name, "target": target, "line": value.lineno, "kind": ctor})
        elif any(b.endswith("models.Model") or b == "Model" for b in bases) and ctor.endswith("Field"):
            columns.append({"name": name, "line": value.lineno, "index": False})
    if table is not None:
        out["models"].append(
            {
                "orm": "sqlalchemy",
                "class": node.name,
                "table": table,
                "line_start": node.lineno,
                "line_end": _end(node),
                "columns": columns,
                "foreign_keys": fks,
                "relationships": rels,
                "indexes": indexes,
                "support": "full",
            }
        )
    elif any(b.endswith("models.Model") for b in bases):
        out["models"].append(
            {
                "orm": "django",
                "class": node.name,
                "table": node.name.lower(),
                "line_start": node.lineno,
                "line_end": _end(node),
                "columns": columns,
                "foreign_keys": [],
                "relationships": rels,
                "indexes": indexes,
                "support": "partial",
            }
        )


def _alembic(tree: ast.Module, out: dict[str, Any]) -> None:
    values: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target, ast.Name) and target.id in ("revision", "down_revision") and node.value is not None:
                if isinstance(node.value, ast.Constant):
                    values[target.id] = node.value.value
                    values[f"{target.id}_line"] = node.lineno
    if "revision" not in values:
        return
    creates, drops, alters = [], [], []
    for call in [n for n in ast.walk(tree) if isinstance(n, ast.Call)]:
        name = _dotted(call.func)
        table = _const_str(call.args[0]) if call.args else None
        if not table:
            continue
        if name.endswith("op.create_table"):
            creates.append({"table": table, "line": call.lineno})
        elif name.endswith("op.drop_table"):
            drops.append({"table": table, "line": call.lineno})
        elif name.endswith(("op.add_column", "op.drop_column", "op.alter_column")):
            alters.append({"table": table, "line": call.lineno})
    out["migration"] = {
        "tool": "alembic",
        "revision": str(values["revision"]),
        "down_revision": values.get("down_revision"),
        "line": values.get("revision_line"),
        "creates": creates,
        "drops": drops,
        "alters": alters,
    }


def _django_urls(tree: ast.Module, out: dict[str, Any]) -> None:
    for call in [n for n in ast.walk(tree) if isinstance(n, ast.Call)]:
        if _dotted(call.func) in ("path", "re_path", "url") and call.args and _const_str(call.args[0]) is not None:
            handler = _dotted(call.args[1]) if len(call.args) > 1 else ""
            out["routes"].append(
                {
                    "method": "ANY",
                    "path": "/" + str(_const_str(call.args[0])).lstrip("^/"),
                    "handler": handler,
                    "line_start": call.lineno,
                    "line_end": _end(call),
                    "framework": "django",
                    "router": "urlpatterns",
                    "auth": [],
                    "request_model": None,
                    "response_model": None,
                    "support": "partial",
                    "prefix_resolved": False,
                }
            )


_DESERIALIZE = {
    "pickle.loads",
    "pickle.load",
    "marshal.loads",
    "marshal.load",
    "dill.loads",
    "shelve.open",
    "jsonpickle.decode",
}


def _python_signals(tree: ast.Module, out: dict[str, Any]) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            broad = node.type is None or _dotted(node.type) in ("Exception", "BaseException")
            if broad and len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Continue)):
                out["signals"].append(
                    {"rule": "swallowed_exception", "line": node.lineno, "detail": "broad exception caught and ignored"}
                )
            elif node.type is None:
                out["signals"].append({"rule": "bare_except", "line": node.lineno, "detail": "bare except"})
        if not isinstance(node, ast.Call):
            continue
        name = _dotted(node.func)
        if name in ("eval", "exec"):
            out["signals"].append({"rule": "dynamic_execution", "line": node.lineno, "detail": f"{name}() call"})
        elif name in _DESERIALIZE:
            out["signals"].append({"rule": "unsafe_deserialization", "line": node.lineno, "detail": f"{name}()"})
        elif name in ("yaml.load", "yaml.load_all") and not any(
            k.arg == "Loader" and "Safe" in _dotted(k.value) for k in node.keywords
        ):
            out["signals"].append(
                {"rule": "unsafe_deserialization", "line": node.lineno, "detail": "yaml.load without SafeLoader"}
            )
        elif name in ("os.system", "os.popen") or (
            name.startswith("subprocess.")
            and any(
                k.arg == "shell" and isinstance(k.value, ast.Constant) and k.value.value is True for k in node.keywords
            )
        ):
            out["signals"].append({"rule": "shell_execution", "line": node.lineno, "detail": f"{name} with a shell"})
        elif name.endswith(".execute") and node.args and isinstance(node.args[0], (ast.JoinedStr, ast.BinOp)):
            out["signals"].append(
                {
                    "rule": "sql_string_construction",
                    "line": node.lineno,
                    "detail": "SQL built with string formatting passed to execute()",
                }
            )
        elif any(
            k.arg == "verify" and isinstance(k.value, ast.Constant) and k.value.value is False for k in node.keywords
        ):
            out["signals"].append(
                {"rule": "tls_verification_disabled", "line": node.lineno, "detail": f"{name}(verify=False)"}
            )


# ── JavaScript / TypeScript (heuristic) ─────────────────────────────────────

_JS_IMPORT = re.compile(r"""^\s*import\s+(?:[\w*{}\s,]+\s+from\s+)?['"]([^'"]+)['"]""", re.MULTILINE)
_JS_REQUIRE = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")
_JS_FUNC = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)", re.MULTILINE
)
_JS_ARROW = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(", re.MULTILINE)
_JS_CLASS = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)", re.MULTILINE)
_JS_ROUTE = re.compile(r"""\b([A-Za-z_$][\w$]*)\.(get|post|put|patch|delete|all)\(\s*['"`]([^'"`]+)['"`]""")
_JS_EVAL = re.compile(r"\beval\s*\(|new\s+Function\s*\(")


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _javascript(path: str, text: str, out: dict[str, Any]) -> dict[str, Any]:
    out["module"] = path
    for regex in (_JS_IMPORT, _JS_REQUIRE):
        for m in regex.finditer(text):
            spec = m.group(1)
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec)) if spec.startswith(".") else spec
            out["imports"].append(
                {
                    "module": target,
                    "names": [],
                    "line": _line_of(text, m.start()),
                    "relative": spec.startswith("."),
                    "raw": spec,
                }
            )
    for regex, kind in ((_JS_CLASS, "class"), (_JS_FUNC, "function"), (_JS_ARROW, "function")):
        for m in regex.finditer(text):
            line = _line_of(text, m.start())
            out["symbols"].append(
                {
                    "kind": kind,
                    "name": m.group(1),
                    "qualname": m.group(1),
                    "line_start": line,
                    "line_end": line,
                    "decorators": [],
                    "signature": None,
                    "async": False,
                }
            )
    for m in _JS_ROUTE.finditer(text):
        if m.group(1) in ("app", "router", "server", "api", "routes") or m.group(1).endswith("Router"):
            line = _line_of(text, m.start())
            out["routes"].append(
                {
                    "method": m.group(2).upper() if m.group(2) != "all" else "ANY",
                    "path": m.group(3),
                    "handler": None,
                    "line_start": line,
                    "line_end": line,
                    "framework": "express",
                    "router": m.group(1),
                    "auth": [],
                    "request_model": None,
                    "response_model": None,
                    "support": "heuristic",
                    "prefix_resolved": False,
                }
            )
    for m in _JS_EVAL.finditer(text):
        out["signals"].append(
            {"rule": "dynamic_execution", "line": _line_of(text, m.start()), "detail": "eval()/new Function()"}
        )
    return out


# ── SQL (heuristic DDL) ─────────────────────────────────────────────────────

_SQL_TABLE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)[`\"\]]?\s*\(", re.IGNORECASE)
_SQL_REF = re.compile(r"references\s+[`\"\[]?([\w.]+)[`\"\]]?\s*(?:\(\s*[`\"]?(\w+))?", re.IGNORECASE)


def _sql(text: str, out: dict[str, Any]) -> dict[str, Any]:
    matches = list(_SQL_TABLE.finditer(text))
    for i, m in enumerate(matches):
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end() : body_end]
        fks = [
            {
                "column": None,
                "target_table": r.group(1),
                "target_column": r.group(2),
                "line": _line_of(text, m.end() + r.start()),
            }
            for r in _SQL_REF.finditer(body)
        ]
        out["models"].append(
            {
                "orm": "sql",
                "class": None,
                "table": m.group(1),
                "line_start": _line_of(text, m.start()),
                "line_end": _line_of(text, body_end - 1),
                "columns": [],
                "foreign_keys": fks,
                "relationships": [],
                "indexes": [],
                "support": "heuristic",
            }
        )
    return out
