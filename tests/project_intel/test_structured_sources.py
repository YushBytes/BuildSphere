"""Source truth: syntax locations, conservative links and bounded API declarations."""

import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from src.boom.engine import TaskCancelled
from src.project_intel import analyzers, architecture, javascript, module_resolution, service
from src.project_intel.api_documents import parse_document
from src.project_intel.archive import ArchiveError, ArchiveLimits, read_archive


def js(path, text):
    return analyzers.analyze_file(path, "typescript" if path.endswith((".ts", ".tsx")) else "javascript", text)


def test_express_configuration_getters_do_not_become_routes():
    result = js(
        "server.js",
        'import express from "express";\nconst app = express();\n'
        'const etag = app.get("etag fn");\napp.get("/not-a-registration");\n'
        'app.get("/status", handler);\nrouter.get("setting");\n',
    )
    assert [(route["method"], route["path"]) for route in result["routes"]] == [("GET", "/status")]


def test_multiline_typescript_has_real_unicode_ranges_and_no_comment_symbols():
    source = (
        '// function pretend() {}\nconst text = "function fictional() {}";\n'
        "export interface Reader { read(): string; }\nexport enum State { Ready, Done }\n"
        "export function café(\n value: string\n): string {\n return value;\n}\n"
        "export const View = () => <main>Ready</main>;\n"
    )
    result = js("view.tsx", source)
    assert result["support"] == "structured"
    symbols = {item["name"]: item for item in result["symbols"]}
    assert {"Reader", "read", "State", "café", "View"} <= symbols.keys()
    assert not {"pretend", "fictional"} & symbols.keys()
    assert (symbols["café"]["line_start"], symbols["café"]["line_end"]) == (5, 9)
    assert symbols["Reader"]["kind"] == "interface"
    assert symbols["View"]["kind"] == "function"
    assert {item["name"] for item in result["exports"]} == {"Reader", "State", "café", "View"}


def test_mutable_declarations_are_variables_and_only_const_bindings_are_constants():
    result = js("bindings.ts", "var first = 1;\nlet second = 2;\nconst\nthird = 3;\nconst run = () => first;\n")
    assert {symbol["name"]: symbol["kind"] for symbol in result["symbols"]} == {
        "first": "variable",
        "second": "variable",
        "third": "constant",
        "run": "function",
    }
    assert all(
        " = " not in symbol["signature"] for symbol in result["symbols"] if symbol["kind"] in {"constant", "variable"}
    )


def test_imported_calls_resolve_only_unique_explicit_exports_and_ignore_shadowed_parameters():
    files = [
        js("util.ts", "export function work() {}\n"),
        js(
            "main.ts",
            "import { work as run } from './util';\nfunction go() { run(); }\n"
            "function shadow(run: Function) { run(); }\nfunction outer(run: Function) { function inner() { run(); } }",
        ),
    ]
    edges = javascript.relationships(files, architecture.resolve_internal_imports(files))
    assert [(edge["source"], edge["target"]) for edge in edges] == [(("main.ts", "go"), ("util.ts", "work"))]


def test_ambiguous_extensions_and_unexported_symbols_are_not_linked():
    files = [
        js("lib.ts", "function privateFn() {}"),
        js("lib.tsx", "export function privateFn() {}"),
        js("main.ts", "import { privateFn } from './lib'; function go() { privateFn(); }"),
    ]
    assert architecture.resolve_internal_imports(files) == []
    assert javascript.relationships(files, []) == []
    files.pop(1)
    assert javascript.relationships(files, architecture.resolve_internal_imports(files)) == []


def test_malformed_code_is_partial_and_does_not_create_broken_declarations():
    result = js("broken.ts", "function valid() {}\nfunction broken( {\n")
    assert result["support"] == "structured_partial"
    assert [symbol["name"] for symbol in result["symbols"]] == ["valid"]
    assert result["diagnostics"] and result["error"].startswith("syntax_errors")


def test_route_identity_and_literal_mount_are_distinct_from_syntactic_guesses():
    result = js(
        "server.js",
        "import express, { Router } from 'express';\nconst app = express();\n"
        "const routes = Router();\napp.use('/v1', routes);\nroutes.get('/items', list);\n"
        "app.post(variable, save);\nserver.get('/guess', unknown);\n",
    )
    routes = {route["path"]: route for route in result["routes"]}
    assert set(routes) == {"/v1/items", "/guess"}
    assert routes["/v1/items"]["support"] == "structured"
    assert routes["/v1/items"]["prefix_resolved"] is True
    assert routes["/guess"]["reachability"] == "unresolved_receiver"


def test_tsconfig_aliases_are_local_and_ambiguous_paths_stay_unresolved():
    configs = {"tsconfig.json": json.dumps({"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}})}
    file = js("src/main.ts", "import { work } from '@/util';")
    file["module_aliases"] = module_resolution.aliases(configs, file["path"])
    imp = file["imports"][0]
    assert module_resolution.resolve(imp, file, {"src/util.ts"}) == ("src/util.ts", "resolved")
    assert module_resolution.resolve(imp, file, {"src/util.ts", "src/util.tsx"}) == (None, "ambiguous")
    assert module_resolution.aliases({"tsconfig.json": "{/* JSONC unsupported */}"}, file["path"]) == {}
    file["module_aliases"] = {"@/*": ["../../*"]}
    assert module_resolution.resolve(imp, file, {"../../util.ts"})[0] is None


def test_alias_patterns_and_replacements_have_source_path_budgets():
    config = {"compilerOptions": {"paths": {"@/*": ["src/*", "x" * 501], "x" * 201: ["src/*"]}}}
    assert module_resolution.aliases({"tsconfig.json": json.dumps(config)}, "main.ts") == {"@/*": ["src/*"]}


def test_derived_static_facts_cannot_amplify_beyond_the_intermediate_budget(tmp_path, monkeypatch):
    blobs = service.BlobStore(
        "0f0f0f0f-0000-4000-8000-000000000001", "0f0f0f0f-0000-4000-8000-000000000002", root=tmp_path
    )
    source = b"export function source() {}\n"
    files = service.ingest(
        [("source.ts", source, len(source))],
        blobs,
        service.Limits(max_files=10, max_file_bytes=10000, max_snapshot_bytes=10000),
    ).files
    monkeypatch.setattr(
        service, "get_settings", lambda: SimpleNamespace(pi_max_report_bytes=64, pi_max_file_bytes=10000)
    )
    with pytest.raises(service.ImportFailure) as error:
        service.static_analysis(files, blobs)
    assert error.value.code == "ANALYSIS_LIMIT_EXCEEDED"


SPEC = """openapi: 3.1.0
info:
  title: Sample
  version: '1'
paths:
  /items:
    get:
      operationId: listItems
      security: [{bearer: []}]
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema: {$ref: 'https://example.com/never-fetched.json'}
components:
  securitySchemes:
    bearer: {type: http, scheme: bearer}
"""


def test_api_yaml_evidence_auth_and_external_references_are_declarations_only():
    result = analyzers.analyze_file("openapi.yaml", "yaml", SPEC)
    assert result["support"] == "structured"
    (route,) = result["routes"]
    assert (route["method"], route["path"], route["line_start"], route["line_end"]) == ("GET", "/items", 8, 15)
    assert route["auth"] == ["bearer"] and route["reachability"] == "specification_only"
    assert result["api_specification"]["external_references_not_fetched"] == 1
    assert result["api_specification"]["security_schemes"] == ["bearer"]


@pytest.mark.parametrize(
    "source",
    [
        "!!python/object/apply:os.system ['echo bad']",
        "openapi: 3.1.0\ninfo: &x {title: x, version: '1'}\npaths: *x",
        "openapi: 3.1.0\ninfo: {title: first, title: duplicate, version: '1'}\npaths: {}",
        '{"openapi":"3.1.0","info":{"title":"x"},"paths":{}}',
        "[" * 42 + "0" + "]" * 42,
        "x" * (512 * 1024 + 1),
    ],
    ids=["unsafe-tag", "yaml-alias", "duplicate-key", "missing-version", "nesting-budget", "size-budget"],
)
def test_api_documents_refuse_unsafe_ambiguous_or_unbounded_data(source):
    with pytest.raises(ValueError):
        parse_document(source)


def test_invalid_api_operation_is_failed_instead_of_fabricating_an_endpoint():
    result = analyzers.analyze_file("openapi.yaml", "yaml", SPEC.replace("responses:", "not_responses:"))
    assert result["support"] == "failed"
    assert result["routes"] == []


def test_environment_evidence_keeps_names_and_lines_without_values():
    python = analyzers.analyze_file(
        "config.py", "python", "import os\nurl = os.getenv('DATABASE_URL', 'hidden-default')\n"
    )
    typescript = js("config.ts", "const url = process.env.DATABASE_URL;\nconst mode = import.meta.env.MODE;\n")
    assert python["environment_reads"] == [{"name": "DATABASE_URL", "line": 2, "method": "python_ast"}]
    assert [read["name"] for read in typescript["environment_reads"]] == ["DATABASE_URL", "MODE"]
    assert "hidden-default" not in json.dumps(python)


def test_signatures_do_not_publish_detected_credentials_or_constant_values():
    value = "ghp_" + "a" * 36
    python = analyzers.analyze_file("x.py", "python", f"def run(password='{value}'):\n return 1\n")
    typescript = js("x.ts", f"const value = '{value}';\nfunction run(password = '{value}') {{ return 1; }}")
    assert value not in json.dumps(python) and value not in json.dumps(typescript)
    assert "[redacted]" in python["symbols"][0]["signature"]


def test_public_document_metadata_redacts_detected_credentials_without_changing_source_identity():
    token = "ghp_" + "a" * 36
    specification = analyzers.analyze_file("api/openapi.yaml", "yaml", SPEC.replace("Sample", token))
    markup = analyzers.analyze_file(
        "public.html", "html", f'<title>{token}</title><meta name="generator" content="{token}">'
    )
    assert token not in json.dumps(specification) and token not in json.dumps(markup)
    assert specification["api_specification"]["title"] == "[redacted]"
    assert markup["public_observations"]["title"] == "[redacted]"
    assert specification["path"] == "api/openapi.yaml" and markup["path"] == "public.html"


def test_openapi_schema_summaries_do_not_copy_examples_defaults_or_expand_references():
    document = {
        "openapi": "3.1.0",
        "info": {"title": "Contract", "version": "1"},
        "paths": {
            "/items": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"name": {"type": "string"}},
                                    "required": ["name"],
                                    "example": "never-publish-this-value",
                                    "default": "never-publish-this-value",
                                }
                            }
                        }
                    },
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Item"}}},
                        }
                    },
                }
            }
        },
        "components": {"schemas": {"Item": {"type": ["object", "null"], "properties": {"name": {"type": "string"}}}}},
    }
    result = analyzers.analyze_file("openapi.json", "json", json.dumps(document))
    assert result["support"] == "structured"
    assert result["routes"][0]["request_schemas"][0]["schema"]["property_names"] == ["name"]
    assert "never-publish-this-value" not in json.dumps(result)
    assert result["api_specification"]["schema_declarations"][0]["name"] == "Item"


def test_unicode_normalized_archive_collisions_are_rejected():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("caf\u00e9.py", "pass")
        archive.writestr("cafe\u0301.py", "pass")
    with pytest.raises(ArchiveError) as error:
        read_archive(stream.getvalue(), ArchiveLimits(10000, 10, 1000, 10000, 100))
    assert error.value.code == "DUPLICATE_PATH"


def test_archive_cancellation_is_checked_during_decompressed_reads():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("large.py", "# source\n" * 30000)
    checkpoints = []

    def cancel():
        checkpoints.append(True)
        if len(checkpoints) == 3:
            raise TaskCancelled("controlled cancellation checkpoint")

    with pytest.raises(TaskCancelled, match="controlled cancellation"):
        read_archive(stream.getvalue(), ArchiveLimits(1000000, 10, 1000000, 1000000, 100), check=cancel)
    assert len(checkpoints) == 3
