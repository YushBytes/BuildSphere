import re

import pytest

from src.code_generator.generator import (
    generate_prisma_schema,
    generate_api_routes,
    generate_components,
    generate_project,
)
from src.code_generator.templates import PRISMA_MODEL_TEMPLATES


REQUIRED_MODELS = {
    "users": "User",
    "bookings": "Booking",
    "subscriptions": "Subscription",
    "invoices": "Invoice",
    "products": "Product",
}


@pytest.mark.parametrize("table,model_name", REQUIRED_MODELS.items())
def test_known_models_have_no_doubled_braces(table, model_name):
    assert table in PRISMA_MODEL_TEMPLATES
    template = PRISMA_MODEL_TEMPLATES[table]
    assert "{{" not in template
    assert "}}" not in template
    assert template.startswith(f"model {model_name} {{")


def test_generated_schema_is_valid_prisma_syntax():
    manifest = {"db_tables": list(REQUIRED_MODELS.keys())}
    schema = generate_prisma_schema(manifest)

    # No literal double braces anywhere in the final output — the bug this
    # test exists to catch was `model Booking {{ ... }}` instead of `{ ... }`.
    assert "{{" not in schema
    assert "}}" not in schema

    for model_name in REQUIRED_MODELS.values():
        assert re.search(rf"model {model_name} \{{", schema)

    # Every opened brace must be balanced by exactly one close.
    assert schema.count("{") == schema.count("}")


def test_fallback_model_for_unknown_table_is_valid_syntax():
    manifest = {"db_tables": ["totally_unknown_table"]}
    schema = generate_prisma_schema(manifest)
    assert "{{" not in schema
    assert schema.count("{") == schema.count("}")
    assert "model TotallyUnknownTable {" in schema


def test_generate_api_routes_uses_expected_paths():
    manifest = {"api_routes": ["/api/auth", "/api/checkout"]}
    files = generate_api_routes(manifest)
    assert "src/app/api/auth/route.ts" in files
    assert "src/app/api/checkout/route.ts" in files
    assert "NextRequest" in files["src/app/api/auth/route.ts"]


def test_generate_components_uses_tag_results():
    manifest = {"ui_components": ["LoginButton"]}
    tag_results = [{"component": "LoginButton", "props": ["userId"], "api_route": "/api/auth", "plugin": "google_auth", "description": "login"}]
    files = generate_components(manifest, tag_results)
    content = files["src/components/LoginButton.tsx"]
    assert "userId" in content
    assert "export default function LoginButton" in content


def test_generate_project_slugifies_business_name_and_stays_in_workspace(tmp_path, monkeypatch):
    from pathlib import Path
    from src import config as config_module

    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    config_module.get_settings.cache_clear()
    try:
        manifest = {
            "business_name": "../../evil",
            "db_tables": ["users"],
            "api_routes": [],
            "ui_components": [],
            "env_vars": [],
            "plugins": ["google_auth"],
        }
        summary = generate_project(manifest, [])
        output_dir = Path(summary["output_dir"]).resolve()

        assert output_dir == tmp_path.resolve() or tmp_path.resolve() in output_dir.parents
        assert ".." not in output_dir.name
    finally:
        config_module.get_settings.cache_clear()
