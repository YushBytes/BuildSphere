"""Bounded JS/JSX/TS/TSX syntax extraction. No evaluation or module loading.

Tree-sitter proves syntax locations, not runtime dispatch or deployed reachability.
Only literal route declarations on imported Express instances are recognized.
"""

import posixpath
import re
import time
from typing import Any

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from src.quality.secrets import redact

from .analyzers import call_signal

JS = Language(tree_sitter_javascript.language())
TS = Language(tree_sitter_typescript.language_typescript())
TSX = Language(tree_sitter_typescript.language_tsx())
DECLARATIONS = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "method_definition": "method",
    "method_signature": "method",
    "abstract_method_signature": "method",
    "class_declaration": "class",
    "abstract_class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "type_alias_declaration": "type",
}


def _text(node: Node | None) -> str:
    return (node.text or b"").decode("utf-8", errors="replace") if node else ""


def _string(node: Node | None) -> str | None:
    if node is None or node.type not in {"string", "string_literal"}:
        return None
    # Escaped/computed paths remain unresolved rather than being guessed.
    raw = _text(node)
    return raw[1:-1] if len(raw) >= 2 and "\\" not in raw else None


def _walk(root: Node):
    pending = [root]
    count = 0
    while pending:
        node = pending.pop()
        count += 1
        if count > 200_000:
            raise ValueError("syntax_node_budget")
        yield node
        pending.extend(reversed(node.named_children))


def analyze(path: str, language: str, text: str, out: dict[str, Any]) -> dict[str, Any]:
    grammar = TSX if path.endswith(".tsx") else TS if language == "typescript" else JS
    parser = Parser(grammar)
    deadline = time.monotonic() + 2.0
    source_bytes = text.encode()
    tree = parser.parse(
        lambda offset, _: source_bytes[offset : offset + 4096], progress_callback=lambda *_: time.monotonic() > deadline
    )
    out.update(
        module=path, parser="tree_sitter", parser_version="0.27.0", support="structured", exports=[], diagnostics=[]
    )
    if tree is None:
        out.update(support="failed", error="parse_budget_exceeded")
        return out
    root = tree.root_node
    if root.has_error:
        out["support"] = "structured_partial"
        out["error"] = "syntax_errors: valid declarations outside error subtrees only"
    owners: dict[int, str] = {}
    scopes: dict[str, int] = {}
    # Unnamed callbacks own their bodies too. Never attribute their branches
    # to the enclosing handler. Track lexical ownership in one preorder pass.
    signal_owners: dict[int, dict[str, int]] = {}
    try:
        nodes = list(_walk(root))
    except ValueError:
        out.update(support="failed", error="syntax_node_budget")
        return out
    error_regions: set[int] = set()
    for node in nodes:
        if node.type != "program" and (
            node.has_error or node.is_missing or (node.parent is not None and node.parent.id in error_regions)
        ):
            error_regions.add(node.id)
    imports = out["imports"]
    for node in nodes:
        if node.type == "ERROR" or node.is_missing:
            if len(out["diagnostics"]) < 20:
                out["diagnostics"].append({"code": "syntax_error", "line": node.start_point.row + 1})
        if node.id in error_regions:
            continue
        if (
            node.id not in signal_owners
            and node.parent
            and node.parent.id in signal_owners
            and node.type
            not in {
                "arrow_function",
                "function_expression",
                "generator_function",
                "function_declaration",
                "generator_function_declaration",
                "method_definition",
                "class_declaration",
                "class",
            }
        ):
            cues = signal_owners[node.parent.id]
            signal_owners[node.id] = cues
            if node.type in {"if_statement", "switch_statement", "ternary_expression"}:
                cues.setdefault("branch", node.start_point.row + 1)
            elif node.type == "await_expression":
                cues.setdefault("await", node.start_point.row + 1)
            elif node.type == "call_expression":
                hint = call_signal(_text(node.child_by_field_name("function")))
                if hint:
                    cues.setdefault(hint, node.start_point.row + 1)
        if node.type == "member_expression":
            receiver = _text(node.child_by_field_name("object"))
            name = _text(node.child_by_field_name("property"))
            if receiver in {"process.env", "import.meta.env"} and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name):
                out["environment_reads"].append(
                    {"name": name, "line": node.start_point.row + 1, "method": "tree_sitter"}
                )
        if node.type == "import_statement":
            source = _string(node.child_by_field_name("source"))
            if source:
                bindings: dict[str, str] = {}
                for child in _walk(node):
                    if child.type == "import_specifier":
                        name = _text(child.child_by_field_name("name"))
                        bindings[_text(child.child_by_field_name("alias")) or name] = name
                    elif child.type == "import_clause":
                        for item in child.named_children:
                            if item.type == "identifier":
                                bindings[_text(item)] = "default"
                    elif child.type == "namespace_import":
                        bindings[_text(child.named_children[-1])] = "*"
                imports.append(_import(path, source, node, bindings))
        elif node.type == "call_expression" and _text(node.child_by_field_name("function")) == "require":
            args = node.child_by_field_name("arguments")
            source = _string(args.named_children[0]) if args and args.named_children else None
            if source:
                parent = node.parent
                name = (
                    _text(parent.child_by_field_name("name")) if parent and parent.type == "variable_declarator" else ""
                )
                imports.append(_import(path, source, node, {name: "*"} if name else {}))
        if node.has_error or node.type in {"comment", "string", "template_string"}:
            continue
        kind = DECLARATIONS.get(node.type)
        name = _text(node.child_by_field_name("name")) if kind else ""
        declaration = node
        if node.type == "variable_declarator" and node.id not in error_regions:
            value = node.child_by_field_name("value")
            variable = node.child_by_field_name("name")
            if variable and variable.type == "identifier":
                name = _text(variable)
                kind = (
                    "function"
                    if value and value.type in {"arrow_function", "function_expression", "generator_function"}
                    else "constant"
                    if node.parent
                    and node.parent.type == "lexical_declaration"
                    and node.parent.children[0].type == "const"
                    else "variable"
                )
        if not kind or not name:
            continue
        parent = node.parent
        owner = ""
        while parent:
            if parent.id in owners:
                owner = owners[parent.id]
                break
            parent = parent.parent
        qualified = f"{owner}.{name}" if owner else name
        scopes[qualified] = scopes.get(qualified, 0) + 1
        qual = qualified if scopes[qualified] == 1 else f"{qualified}@{node.start_point.row + 1}"
        if kind in {"function", "class", "method", "interface", "enum"}:
            owners[node.id] = qual
        implementation = (
            node.child_by_field_name("value") if node.type == "variable_declarator" and kind == "function" else node
        )
        implementation = implementation or node
        body = implementation.child_by_field_name("body")
        signature = (
            f"declaration {name}"
            if kind in {"constant", "variable"}
            else redact(
                source_bytes[node.start_byte : (body.start_byte if body else node.end_byte)].decode(errors="replace")
            )[:300]
        )
        symbol = {
            "kind": kind,
            "name": name,
            "qualname": qual,
            "line_start": node.start_point.row + 1,
            "line_end": max(node.start_point.row + 1, node.end_point.row + (1 if node.end_point.column else 0)),
            "signature": signature,
            "decorators": [],
            "async": any(child.type == "async" for child in implementation.children),
            "scope": owner,
        }
        if kind in {"function", "method"} and body:
            signals = {"async": implementation.start_point.row + 1} if symbol["async"] else {}
            symbol["teaching_signals"] = signals
            signal_owners[implementation.id] = signals
        parameters = implementation.child_by_field_name("parameters") or implementation.child_by_field_name("parameter")
        symbol["parameters"] = (
            sorted({_text(child) for child in _walk(parameters) if child.type == "identifier"}) if parameters else []
        )
        symbol["bases"] = []
        if kind in {"class", "interface"}:
            for child in node.named_children:
                if child.type in {"class_heritage", "extends_type_clause"}:
                    for part in child.named_children:
                        raw = _text(part).removeprefix("extends ").removeprefix("implements ").strip()
                        if re.fullmatch(r"[A-Za-z_$][\w$]*", raw):
                            symbol["bases"].append({"name": raw, "line": part.start_point.row + 1})
        out["symbols"].append(symbol)
        parent = declaration.parent
        while parent and parent.type in {"lexical_declaration", "variable_declaration"}:
            parent = parent.parent
        if parent and parent.type == "export_statement":
            out["exports"].append(
                {"name": "default" if any(c.type == "default" for c in parent.children) else name, "local": qual}
            )
    out["ambiguous_symbols"] = [name for name, count in scopes.items() if count > 1]
    express = {local for imp in imports if imp["raw"] == "express" for local in imp["bindings"]}
    routers: set[str] = set()
    # Router identity must be observed from an Express import/constructor.
    for node in nodes:
        if node.type == "variable_declarator" and node.id not in error_regions:
            value = node.child_by_field_name("value")
            if value and value.type == "call_expression":
                ctor = _text(value.child_by_field_name("function"))
                if (
                    ctor in express
                    or any(ctor == f"{name}.Router" for name in express)
                    or any(
                        ctor == local and imported == "Router"
                        for imp in imports
                        if imp["raw"] == "express"
                        for local, imported in imp["bindings"].items()
                    )
                ):
                    routers.add(_text(node.child_by_field_name("name")))
    prefixes: dict[str, str] = {}
    mounts: dict[str, set[str]] = {}
    for node in nodes:
        if node.type != "call_expression" or node.id in error_regions:
            continue
        function = _text(node.child_by_field_name("function"))
        args_node = node.child_by_field_name("arguments")
        args = args_node.named_children if args_node else []
        if function.endswith(".use") and function.rsplit(".", 1)[0] in routers and len(args) >= 2:
            prefix = _string(args[0])
            target = _text(args[1])
            if prefix is not None and target in routers:
                mounts.setdefault(target, set()).add(prefix)
    prefixes = {name: next(iter(values)) for name, values in mounts.items() if len(values) == 1}
    for node in nodes:
        if node.type not in {"call_expression", "new_expression"} or node.id in error_regions:
            continue
        fn = _text(node.child_by_field_name("function") or node.child_by_field_name("constructor"))
        args_node = node.child_by_field_name("arguments")
        args = args_node.named_children if args_node else []
        parent = node.parent
        caller = None
        while parent:
            if parent.id in owners:
                caller = owners[parent.id]
                break
            parent = parent.parent
        if caller and fn and len(fn) < 200:
            out["calls"].append({"caller": caller, "callee": fn, "line": node.start_point.row + 1})
        if "." in fn and args:
            router, method = fn.rsplit(".", 1)
            route = _string(args[0])
            if (
                (router in routers or router in {"app", "router", "server", "api", "routes"})
                and method in {"get", "post", "put", "patch", "delete", "options", "head", "all"}
                and route is not None
                and len(args) >= 2
            ):
                handler = _text(args[-1]) if args[-1].type == "identifier" else None
                out["routes"].append(
                    {
                        "method": method.upper() if method != "all" else "ANY",
                        "path": prefixes.get(router, "").rstrip("/") + route,
                        "handler": handler,
                        "line_start": node.start_point.row + 1,
                        "line_end": node.end_point.row + 1,
                        "framework": "express" if router in routers else "express_style",
                        "router": router,
                        "auth": [],
                        "request_model": None,
                        "response_model": None,
                        "support": "structured" if router in routers else "heuristic",
                        "prefix_resolved": router in prefixes,
                        "reachability": "declared_only" if router in routers else "unresolved_receiver",
                    }
                )
        if fn in {"eval", "Function"}:
            out["signals"].append(
                {"rule": "dynamic_execution", "line": node.start_point.row + 1, "detail": "dynamic code declaration"}
            )
    return out


def _import(path: str, source: str, node: Node, bindings: dict[str, str]) -> dict[str, Any]:
    return {
        "module": posixpath.normpath(posixpath.join(posixpath.dirname(path), source))
        if source.startswith(".")
        else source,
        "raw": source,
        "names": list(bindings.values()),
        "bindings": bindings,
        "relative": source.startswith("."),
        "line": node.start_point.row + 1,
        "method": "tree_sitter",
    }


def relationships(static: list[dict[str, Any]], module_edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Conservative lexical calls/imported exports. Ambiguous/dynamic dispatch is left unresolved."""
    by_path = {file["path"]: file for file in static}
    edges = []
    for file in static:
        if file.get("parser") != "tree_sitter":
            continue
        symbols = {symbol["qualname"]: symbol for symbol in file["symbols"]}
        imported: dict[str, tuple[str, str]] = {}
        for imp in file["imports"]:
            targets = {
                edge["target"]
                for edge in module_edges
                if edge["source"] == file["path"] and imp["module"] in edge.get("specifiers", [])
            }
            if len(targets) != 1:
                continue
            target = by_path[next(iter(targets))]
            exported = target.get("exports", [])
            exports = {
                item["name"]: item["local"]
                for item in exported
                if sum(other["name"] == item["name"] for other in exported) == 1
            }
            for local, name in imp.get("bindings", {}).items():
                if name == "*":
                    for exported, symbol in exports.items():
                        imported[f"{local}.{exported}"] = (target["path"], symbol)
                elif name in exports:
                    imported[local] = (target["path"], exports[name])
        for call in file["calls"]:
            caller = symbols.get(call["caller"])
            if caller is None or caller["kind"] not in {"function", "method"}:
                continue
            callee = call["callee"]
            if callee in caller.get("parameters", []) or callee in file.get("ambiguous_symbols", []):
                continue
            scope = call["caller"]
            target_key = None
            while scope:
                owner = symbols.get(scope)
                if owner and callee.split(".")[0] in owner.get("parameters", []):
                    break
                candidate = f"{scope}.{callee}"
                if candidate in symbols:
                    if candidate not in file.get("ambiguous_symbols", []) and symbols[candidate]["kind"] in {
                        "function",
                        "method",
                        "class",
                    }:
                        target_key = (file["path"], candidate)
                    break
                scope = scope.rsplit(".", 1)[0] if "." in scope else ""
            else:
                if callee in symbols and symbols[callee]["kind"] in {"function", "method", "class"}:
                    target_key = (file["path"], callee)
                elif callee in imported:
                    target_key = imported[callee]
            if target_key:
                edges.append(
                    {
                        "source": (file["path"], call["caller"]),
                        "target": target_key,
                        "kind": "CALLS",
                        "line": call["line"],
                        "basis": "lexically resolved syntax; runtime dispatch unverified",
                    }
                )
        for symbol in file["symbols"]:
            for base in symbol.get("bases", []):
                target_key = (file["path"], base["name"]) if base["name"] in symbols else imported.get(base["name"])
                if target_key:
                    edges.append(
                        {
                            "source": (file["path"], symbol["qualname"]),
                            "target": target_key,
                            "kind": "IMPLEMENTS",
                            "line": base["line"],
                            "basis": "declared inheritance/implementation",
                        }
                    )
    return edges
