"""Bounded OpenAPI/Swagger parsing. References are inventoried, never fetched or expanded."""

from typing import Any

import yaml
from yaml.nodes import MappingNode, Node
from yaml.tokens import (
    AliasToken,
    AnchorToken,
    BlockEndToken,
    BlockMappingStartToken,
    BlockSequenceStartToken,
    FlowMappingEndToken,
    FlowMappingStartToken,
    FlowSequenceEndToken,
    FlowSequenceStartToken,
)

from .display import safe_display

MAX_DOCUMENT_BYTES = 512 * 1024
METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "trace"}


class _UniqueSafeLoader(yaml.SafeLoader):
    """Refuse ambiguous mappings rather than silently retaining the last value."""

    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            value = self.construct_object(key, deep=deep)
            if not isinstance(value, (str, int, float, bool, type(None))):
                raise ValueError("API specification mapping keys must be scalar values.")
            if value in keys:
                raise ValueError("API specification contains duplicate mapping keys.")
            keys.add(value)
        return super().construct_mapping(node, deep=deep)


def parse_document(text: str) -> tuple[dict[str, Any], MappingNode]:
    if len(text.encode()) > MAX_DOCUMENT_BYTES:
        raise ValueError("API specification exceeds 512 KiB.")
    depth = 0
    try:
        for count, token in enumerate(yaml.scan(text)):
            if count > 50_000:
                raise ValueError("API specification exceeds the token budget.")
            if isinstance(token, (AliasToken, AnchorToken)):
                raise ValueError("YAML aliases and anchors are not supported.")
            if isinstance(
                token, (BlockMappingStartToken, BlockSequenceStartToken, FlowMappingStartToken, FlowSequenceStartToken)
            ):
                depth += 1
            if isinstance(token, (BlockEndToken, FlowMappingEndToken, FlowSequenceEndToken)):
                depth -= 1
            if depth > 40:
                raise ValueError("API specification exceeds the nesting budget.")
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        data = yaml.load(text, Loader=_UniqueSafeLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Use a valid bounded JSON or YAML API specification with safe data types.") from exc
    if not isinstance(data, dict) or not isinstance(node, MappingNode):
        raise ValueError("The API specification must be an object.")
    version = str(data.get("openapi") or data.get("swagger") or "")
    if not (version.startswith(("3.0.", "3.1.")) or version == "2.0"):
        raise ValueError("Supported specifications are OpenAPI 3.0/3.1 and Swagger 2.0.")
    if not isinstance(data.get("info"), dict) or not isinstance(data.get("paths"), dict):
        raise ValueError("API specifications require info and paths objects.")
    if any(not isinstance(data["info"].get(key), str) or not data["info"][key] for key in ("title", "version")):
        raise ValueError("API info requires nonempty title and version strings.")
    if len(data["paths"]) > 1000:
        raise ValueError("API specification exceeds 1,000 paths.")
    return data, node


def _child(node: Node | None, name: str) -> Node | None:
    if isinstance(node, MappingNode):
        return next((value for key, value in node.value if key.value == name), None)
    return None


def _schema_summary(value: Any) -> dict[str, Any]:
    """Bounded declarations only: never copy examples, defaults, enum values or credentials."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    if isinstance(value.get("type"), str) and value["type"] in {
        "object",
        "array",
        "string",
        "number",
        "integer",
        "boolean",
        "null",
    }:
        result["type"] = value["type"]
    reference = value.get("$ref")
    if isinstance(reference, str):
        result["reference"] = reference[:200] if reference.startswith("#/") else "external reference not fetched"
    properties = value.get("properties")
    if isinstance(properties, dict):
        result["property_names"] = [str(name)[:100] for name in properties][:50]
        result["property_count"] = len(properties)
    required = value.get("required")
    if isinstance(required, list):
        result["required_names"] = [name[:100] for name in required[:50] if isinstance(name, str)]
    result["composition"] = [key for key in ("oneOf", "anyOf", "allOf", "items") if key in value]
    return result


def _content_schemas(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return []
    result = []
    if "schema" in value:
        result.append({"media_type": "swagger declaration", "schema": _schema_summary(value["schema"])})
    content = value.get("content", {})
    if isinstance(content, dict):
        for media_type, definition in list(content.items())[:20]:
            if isinstance(definition, dict):
                result.append(
                    {"media_type": str(media_type)[:100], "schema": _schema_summary(definition.get("schema"))}
                )
    return result


def analyze(path: str, text: str, out: dict[str, Any]) -> dict[str, Any]:
    out.update(parser="openapi_safe_yaml", parser_version="6.0.4", support="structured", api_specification={})
    try:
        data, node = parse_document(text)
    except ValueError as exc:
        out.update(support="failed", error=str(exc))
        return out
    refs: set[str] = set()
    pending: list[Any] = [data]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            if isinstance(value.get("$ref"), str):
                refs.add(value["$ref"][:300])
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    security = data.get("components", {}).get("securitySchemes", {}) if isinstance(data.get("components"), dict) else {}
    security = data.get("securityDefinitions", security)
    schemas = data.get("components", {}).get("schemas", {}) if isinstance(data.get("components"), dict) else {}
    schemas = data.get("definitions", schemas)
    paths_node = _child(node, "paths")
    for route, definition in data["paths"].items():
        if (
            not isinstance(route, str)
            or not route.startswith("/")
            or len(route) > 500
            or not isinstance(definition, dict)
        ):
            raise ValueError("API paths must be absolute path templates with object definitions.")
        for method, operation in definition.items():
            if method not in METHODS:
                continue
            if not isinstance(operation, dict) or not isinstance(operation.get("responses"), dict):
                raise ValueError("Each supported operation requires a responses object.")
            operation_node = _child(_child(paths_node, route), method)
            line = operation_node.start_mark.line + 1 if operation_node else 1
            end = (
                operation_node.end_mark.line + (1 if operation_node.end_mark.column else 0) if operation_node else line
            )
            maximum = max(1, out["lines"])
            security_requirements = operation.get("security", data.get("security", []))
            auth = (
                [
                    str(name)[:100]
                    for requirement in security_requirements
                    if isinstance(requirement, dict)
                    for name in requirement
                ]
                if isinstance(security_requirements, list)
                else []
            )
            out["routes"].append(
                {
                    "method": method.upper(),
                    "path": route[:500],
                    "handler": None,
                    "line_start": min(line, maximum),
                    "line_end": min(max(line, end), maximum),
                    "framework": "openapi",
                    "router": None,
                    "auth": auth[:20],
                    "request_model": "declared requestBody/parameters"
                    if operation.get("requestBody") or operation.get("parameters")
                    else None,
                    "response_model": ", ".join(str(code)[:10] for code in operation["responses"]),
                    "support": "structured",
                    "prefix_resolved": False,
                    "reachability": "specification_only",
                    "operation_id": str(operation.get("operationId") or "")[:200],
                    "request_schemas": _content_schemas(operation.get("requestBody")),
                    "response_schemas": {
                        str(code)[:10]: _content_schemas(response)
                        for code, response in list(operation["responses"].items())[:30]
                    },
                }
            )
    out["api_specification"] = {
        "version": str(data.get("openapi") or data.get("swagger")),
        "title": str(data["info"].get("title") or "Untitled API")[:200],
        "paths": len(data["paths"]),
        "operations": len(out["routes"]),
        "schema_names": sorted(str(name)[:100] for name in schemas)[:100] if isinstance(schemas, dict) else [],
        "schema_count": len(schemas) if isinstance(schemas, dict) else 0,
        "schema_declarations_truncated": len(schemas) > 100 if isinstance(schemas, dict) else False,
        "schema_declarations": [
            {"name": str(name)[:100], **_schema_summary(value)} for name, value in list(schemas.items())[:100]
        ]
        if isinstance(schemas, dict)
        else [],
        "security_schemes": sorted(str(name)[:100] for name in security)[:50] if isinstance(security, dict) else [],
        "server_count": len(data.get("servers", [])) if isinstance(data.get("servers"), list) else 0,
        "local_references": sum(ref.startswith("#/") for ref in refs),
        "external_references_not_fetched": sum(not ref.startswith("#/") for ref in refs),
        "limitations": [
            "Structural validation, not full OpenAPI conformance",
            "No API request executed",
            "No reference expansion or external fetch",
            "Server implementation unavailable",
        ],
    }
    out["routes"] = safe_display(out["routes"])
    out["api_specification"] = safe_display(out["api_specification"])
    return out
