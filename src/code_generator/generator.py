import os
import json
import re
import time
import google.generativeai as genai
from dotenv import load_dotenv
from .templates import (
    PRISMA_BASE,
    PRISMA_MODEL_TEMPLATES,
    API_ROUTE_TEMPLATE,
    COMPONENT_TEMPLATE,
    ENV_EXAMPLE_TEMPLATE,
)
from .file_writer import write_project, print_file_tree

load_dotenv()

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.0-flash")


# ── Fallback model for any unknown table ──────────────────────
def _fallback_model(table: str) -> str:
    """
    Returns a generic Prisma model when Gemini fails or table is unknown.
    Never crashes — always returns valid Prisma syntax.
    """
    # Convert snake_case table name to PascalCase model name
    model_name = "".join(word.capitalize() for word in table.split("_"))
    return f'''model {model_name} {{
  id        String   @id @default(cuid())
  name      String?
  data      String?
  createdAt DateTime @default(now())
  updatedAt DateTime @updatedAt
}}'''


# ── 1. Prisma schema generator ─────────────────────────────────
def generate_prisma_schema(manifest: dict) -> str:
    """
    Builds a complete schema.prisma from the manifest db_tables list.
    Uses known templates first, fallback for unknown tables.
    Never calls Gemini for schema — avoids API errors.
    """
    models = []

    for table in manifest.get("db_tables", []):
        if table in PRISMA_MODEL_TEMPLATES:
            # Use pre-built template — no API call needed
            models.append(PRISMA_MODEL_TEMPLATES[table])
            print(f"    ✓ {table} (template)")
        else:
            # Use fallback instead of Gemini — safe and fast
            models.append(_fallback_model(table))
            print(f"    ~ {table} (fallback template)")

    return PRISMA_BASE.format(models="\n\n".join(models))


# ── 2. API route generator ─────────────────────────────────────
def generate_api_routes(manifest: dict) -> dict:
    """
    Generates one Next.js API route file per api_route in the manifest.
    Returns dict of { file_path: content }
    """
    files      = {}
    plugin_map = _build_plugin_route_map(manifest)

    for route in manifest.get("api_routes", []):
        route_path = route.lstrip("/")
        file_path  = f"src/app/{route_path}/route.ts"
        plugin     = plugin_map.get(route, "core")
        db_table   = _route_to_table(route, manifest)

        content = API_ROUTE_TEMPLATE.format(
            description = f"Auto-generated handler for {route}",
            plugin      = plugin,
            db_table    = db_table,
        )
        files[file_path] = content
        print(f"    ✓ {file_path}")

    return files


# ── 3. React component generator ──────────────────────────────
def generate_components(manifest: dict, tag_results: list = None) -> dict:
    """
    Generates one React component per ui_component in the manifest.
    Returns dict of { file_path: content }
    """
    files   = {}
    tag_map = {}

    if tag_results:
        tag_map = {
            r["component"]: r
            for r in tag_results
            if "component" in r
        }

    for component in manifest.get("ui_components", []):
        tag_data  = tag_map.get(component, {})

        props_list        = tag_data.get("props", ["id", "className"])
        api_route         = tag_data.get("api_route", "/api/data")
        plugin            = tag_data.get("plugin", "core")
        description       = tag_data.get("description", f"{component} component")

        props_interface   = "\n  ".join(
            [f"{p}?: string" for p in props_list]
        )
        props_destructure = ", ".join(props_list)

        content = COMPONENT_TEMPLATE.format(
            component         = component,
            description       = description,
            plugin            = plugin,
            api_route         = api_route,
            props_interface   = props_interface,
            props_destructure = props_destructure,
        )

        file_path        = f"src/components/{component}.tsx"
        files[file_path] = content
        print(f"    ✓ {file_path}")

    return files


# ── 4. env.example generator ──────────────────────────────────
def generate_env_example(manifest: dict) -> str:
    """
    Generates a .env.example with all required environment variables.
    """
    env_vars = manifest.get("env_vars", [])
    db_name  = manifest.get(
        "business_name", "myapp"
    ).lower().replace(" ", "_")

    env_lines = "\n".join(
        [f'{var}="your_{var.lower()}_here"' for var in env_vars]
    )

    return ENV_EXAMPLE_TEMPLATE.format(
        db_name            = db_name,
        env_vars_commented = env_lines,
    )


# ── 5. Master generator ────────────────────────────────────────
def generate_project(manifest: dict, tag_results: list = None) -> dict:
    """
    Master function. Takes manifest + optional tag_results.
    Generates and writes all project files to disk.
    Returns summary dict.
    """
    business_name = manifest.get("business_name", "myapp")
    output_dir    = os.path.join(
        "outputs",
        business_name.lower().replace(" ", "-")
    )

    print(f"\n  Generating project: {business_name}")
    print(f"  Output directory:   {output_dir}\n")

    all_files = {}

    # 1. Prisma schema
    print("  [1/4] Generating Prisma schema...")
    schema = generate_prisma_schema(manifest)
    all_files["prisma/schema.prisma"] = schema

    # 2. API routes
    print("\n  [2/4] Generating API routes...")
    api_files = generate_api_routes(manifest)
    all_files.update(api_files)

    # 3. React components
    print("\n  [3/4] Generating React components...")
    component_files = generate_components(manifest, tag_results)
    all_files.update(component_files)

    # 4. env.example
    print("\n  [4/4] Generating .env.example...")
    all_files[".env.example"] = generate_env_example(manifest)
    print("    ✓ .env.example")

    # Write everything to disk
    print("\n  Writing files to disk...")
    written = write_project(output_dir, all_files)

    # Show file tree
    print_file_tree(output_dir)

    return {
        "business_name":   business_name,
        "output_dir":      output_dir,
        "files_generated": len(written),
        "prisma_tables":   len(manifest.get("db_tables", [])),
        "api_routes":      len(manifest.get("api_routes", [])),
        "components":      len(manifest.get("ui_components", [])),
        "plugins":         manifest.get("plugins", []),
        "files":           list(all_files.keys()),
    }


# ── Helper: route → plugin map ─────────────────────────────────
def _build_plugin_route_map(manifest: dict) -> dict:
    return {
        "/api/auth":             "google_auth",
        "/api/session":          "google_auth",
        "/api/user":             "google_auth",
        "/api/checkout":         "subscription",
        "/api/webhooks":         "subscription",
        "/api/webhook/stripe":   "subscription",
        "/api/products":         "inventory",
        "/api/classes":          "class_scheduler",
        "/api/bookings":         "class_scheduler",
        "/api/waivers":          "waiver_signature",
        "/api/appointments":     "booking",
        "/api/email":            "email_alerts",
        "/api/emails/send":      "email_alerts",
        "/api/emails/templates": "email_alerts",
        "/api/inventory":        "inventory",
        "/api/orders":           "inventory",
    }


# ── Helper: route → db table ───────────────────────────────────
def _route_to_table(route: str, manifest: dict) -> str:
    table_map = {
        "/api/auth":             "users",
        "/api/session":          "sessions",
        "/api/user":             "users",
        "/api/checkout":         "subscriptions",
        "/api/webhooks":         "subscriptions",
        "/api/webhook/stripe":   "subscriptions",
        "/api/products":         "products",
        "/api/classes":          "classes",
        "/api/bookings":         "bookings",
        "/api/waivers":          "waivers",
        "/api/appointments":     "appointments",
        "/api/email":            "email_logs",
        "/api/emails/send":      "email_logs",
        "/api/emails/templates": "email_logs",
        "/api/inventory":        "inventory_logs",
        "/api/orders":           "products",
    }
    return table_map.get(route, "data")
