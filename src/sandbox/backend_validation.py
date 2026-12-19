"""Bounded schema evaluation, safe workflow bindings and deterministic measurements."""

import hashlib
import json
import re

from jsonschema import Draft202012Validator

SCHEMA_KEYS = {
    "type",
    "properties",
    "required",
    "items",
    "enum",
    "const",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "additionalProperties",
    "description",
    "title",
    "default",
    "examples",
    "nullable",
}


def response_schema(operation: dict | None, status: int) -> dict | None:
    """OpenAPI exact status takes precedence over a status range and default."""
    schemas = operation.get("schemas", {}) if operation else {}
    return next((schemas[key] for key in [str(status), f"{status // 100}XX", "default"] if key in schemas), None)


def bounded_schema(value: dict, depth: int = 0) -> dict:
    if depth > 8 or len(json.dumps(value)) > 8000 or set(value) - SCHEMA_KEYS:
        raise ValueError("Unsupported or over-budget schema; remote references, patterns and combinators are disabled")
    result = dict(value)
    if value.get("nullable"):
        kind = value.get("type", "object")
        result["type"] = list(dict.fromkeys((kind if isinstance(kind, list) else [kind]) + ["null"]))
    result.pop("nullable", None)
    if "properties" in result:
        if not isinstance(result["properties"], dict) or len(result["properties"]) > 64:
            raise ValueError("Schema property budget exceeded")
        result["properties"] = {key: bounded_schema(item, depth + 1) for key, item in result["properties"].items()}
    for key in ["items", "additionalProperties"]:
        if isinstance(result.get(key), dict):
            result[key] = bounded_schema(result[key], depth + 1)
    try:
        Draft202012Validator.check_schema(result)
    except Exception:
        raise ValueError("The response schema is invalid") from None
    return result


def pointer(value: object, path: str) -> object:
    if not path:
        return value
    if not path.startswith("/"):
        raise ValueError("JSON pointers must start with /")
    for part in path[1:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            if not key.isdecimal() or int(key) >= len(value):
                raise KeyError(key)
            value = value[int(key)]
        elif isinstance(value, dict):
            value = value[key]
        else:
            raise KeyError(key)
    return value


def bindings(value: object, previous: list[object], depth: int = 0) -> object:
    if depth > 8:
        raise ValueError("Workflow binding depth exceeded")
    if isinstance(value, dict):
        return {key: bindings(item, previous, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return [bindings(item, previous, depth + 1) for item in value]
    if not isinstance(value, str):
        return value

    def substitute(match):
        index = int(match.group(1)) - 1
        if index < 0 or index >= len(previous):
            raise ValueError("A workflow binding must reference an earlier measured response")
        resolved = pointer(previous[index], "/" + match.group(2).replace(".", "/"))
        if (
            not isinstance(resolved, (str, int))
            or isinstance(resolved, bool)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(resolved))
        ):
            raise ValueError("Workflow identifiers must be bounded plain strings or integers")
        return str(resolved)

    return re.sub(r"\{\{([0-9]+)\.([A-Za-z0-9_.-]+)\}\}", substitute, value)


def assert_response(step, result: dict, document: object, text: str, duration: float) -> list[dict]:
    outcomes = [
        {
            "kind": "status",
            "passed": result["status"] == step.expected_status,
            "expected": step.expected_status,
            "actual": result["status"],
        }
    ]
    for assertion in step.assertions:
        passed = False
        observed = None
        detail = "The observed response did not match"
        try:
            if assertion.kind in {"json_equals", "json_present", "json_absent", "schema"} and not result.get(
                "json_valid", document is not None
            ):
                outcomes.append(
                    {
                        "kind": assertion.kind,
                        "pointer": assertion.pointer,
                        "passed": False,
                        "detail": "No valid bounded JSON document was observed",
                    }
                )
                continue
            if assertion.kind == "json_equals":
                observed = pointer(document, assertion.pointer)
                passed = type(observed) is type(assertion.expected) and observed == assertion.expected
            elif assertion.kind in {"json_present", "json_absent"}:
                try:
                    pointer(document, assertion.pointer)
                    present = True
                except (KeyError, ValueError, IndexError):
                    present = False
                passed = present if assertion.kind == "json_present" else not present
                observed = present
            elif assertion.kind == "header_equals":
                observed = result.get("headers", {}).get(assertion.pointer.lower())
                passed = observed == assertion.expected
            elif assertion.kind == "body_contains":
                observed = text
                passed = isinstance(assertion.expected, str) and assertion.expected in text
            elif assertion.kind == "latency_ms":
                observed = duration
                passed = isinstance(assertion.expected, (float, int)) and duration <= assertion.expected
            elif assertion.kind == "schema":
                schema = bounded_schema(assertion.schema_value)
                failures = list(Draft202012Validator(schema).iter_errors(document))[:8]
                passed = not failures
                observed = {"schema_valid": passed}
                detail = "; ".join(
                    "/".join(str(part) for part in failure.absolute_path) + ": " + str(failure.validator)
                    for failure in failures
                )
        except (KeyError, ValueError, TypeError, IndexError):
            detail = "The JSON pointer or supported schema could not be evaluated"
        outcomes.append(
            {
                "kind": assertion.kind,
                "pointer": assertion.pointer,
                "passed": passed,
                "detail": None if passed else detail[:300],
                "expected": assertion.expected
                if len(json.dumps(assertion.expected)) <= 512
                else {"excerpt": json.dumps(assertion.expected)[:240], "truncated": True},
                "actual": observed
                if len(json.dumps(observed)) <= 512
                else {"excerpt": json.dumps(observed)[:240], "truncated": True},
            }
        )
    return outcomes


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()
