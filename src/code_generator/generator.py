import re
from typing import List, Optional

from .templates import (
    PRISMA_BASE,
    PRISMA_MODEL_TEMPLATES,
    API_ROUTE_TEMPLATE,
    COMPONENT_TEMPLATE,
    ENV_EXAMPLE_TEMPLATE,
)
from .file_writer import write_project, print_file_tree
from src.security import PROJECT_SLUG_RE, UnsafePathError, safe_join, slugify, validate_relative_path
from src.config import get_settings


# ── Manifest value validation ──────────────────────────────────
# Manifest values come partly from LLM output (and so can be steered by
# prompt injection in a business description). They end up in file paths
# AND inside generated source code, so anything that isn't a plain
# identifier / route is skipped and reported rather than used. The file
# writer independently enforces path containment (defense in depth).
_IDENTIFIER_RE   = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,99}$")
_PROP_RE         = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")
_ROUTE_SEGMENT_RE = re.compile(r"^(?:[A-Za-z0-9_-]{1,100}|\[[A-Za-z0-9_]{1,50}\])$")
_MAX_ROUTE_LENGTH = 200
_DEFAULT_COMPONENT_ROUTE = "/api/data"


def _is_safe_route(route) -> bool:
    if not isinstance(route, str) or not route or len(route) > _MAX_ROUTE_LENGTH:
        return False
    segments = route.strip("/").split("/")
    return route.startswith("/") and all(_ROUTE_SEGMENT_RE.match(s) for s in segments)


def _is_identifier(value, pattern=_IDENTIFIER_RE) -> bool:
    return isinstance(value, str) and bool(pattern.match(value))


def _is_safe_file_path(path: str) -> bool:
    """Same validation the file writer enforces (e.g. rejects Windows device names like 'nul')."""
    try:
        validate_relative_path(path)
        return True
    except UnsafePathError:
        return False


def _one_line(value, limit: int = 200) -> str:
    """For text placed in generated-code comments: no newlines (which could break out of `//`)."""
    return " ".join(str(value).split())[:limit]


def _record_skip(skipped: Optional[list], field: str, value) -> None:
    if skipped is not None:
        skipped.append({"field": field, "value": repr(value)[:100]})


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
def generate_prisma_schema(manifest: dict, skipped: Optional[list] = None) -> str:
    """
    Builds a complete schema.prisma from the manifest db_tables list.
    Uses known templates first, fallback for unknown tables.
    Never calls Gemini for schema — avoids API errors.
    Table names that aren't plain identifiers are skipped (and recorded in
    `skipped`), since they would be injected into the schema source.
    """
    models = []

    for table in manifest.get("db_tables", []):
        if not _is_identifier(table):
            _record_skip(skipped, "db_tables", table)
            continue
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
def generate_api_routes(manifest: dict, skipped: Optional[list] = None) -> dict:
    """
    Generates one Next.js API route file per api_route in the manifest.
    Returns dict of { file_path: content }. Routes that aren't plain
    '/segment/segment' paths (e.g. containing '..', backslashes, or drive
    letters) are skipped and recorded in `skipped`.
    """
    files      = {}
    plugin_map = _build_plugin_route_map(manifest)

    for route in manifest.get("api_routes", []):
        route_path = route.lstrip("/") if _is_safe_route(route) else ""
        file_path  = f"src/app/{route_path}/route.ts"
        if not route_path or not _is_safe_file_path(file_path):
            _record_skip(skipped, "api_routes", route)
            continue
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
def generate_components(manifest: dict, tag_results: list = None, skipped: Optional[list] = None) -> dict:
    """
    Generates one React component per ui_component in the manifest.
    Returns dict of { file_path: content }. Component names become both a
    file name and a TypeScript identifier, so anything that isn't a plain
    identifier is skipped and recorded in `skipped`; unsafe props / routes
    from Figma tag results are dropped or replaced with safe defaults.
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
        if not _is_identifier(component) or not _is_safe_file_path(f"src/components/{component}.tsx"):
            _record_skip(skipped, "ui_components", component)
            continue
        tag_data  = tag_map.get(component, {})

        props_list = [p for p in tag_data.get("props", ["id", "className"]) if _is_identifier(p, _PROP_RE)]
        api_route  = tag_data.get("api_route", _DEFAULT_COMPONENT_ROUTE)
        if not _is_safe_route(api_route):
            api_route = _DEFAULT_COMPONENT_ROUTE
        plugin      = _one_line(tag_data.get("plugin", "core"))
        description = _one_line(tag_data.get("description", f"{component} component"))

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
def generate_env_example(manifest: dict, skipped: Optional[list] = None) -> str:
    """
    Generates a .env.example with all required environment variables.
    Variable names that aren't plain identifiers are skipped (a newline in
    one could inject arbitrary lines into the env file).
    """
    env_vars = []
    for var in manifest.get("env_vars", []):
        if _is_identifier(var, _PROP_RE):
            env_vars.append(var)
        else:
            _record_skip(skipped, "env_vars", var)
    db_name  = slugify(str(manifest.get("business_name", "myapp")), default="myapp").replace("-", "_")

    env_lines = "\n".join(
        [f'{var}="your_{var.lower()}_here"' for var in env_vars]
    )

    return ENV_EXAMPLE_TEMPLATE.format(
        db_name            = db_name,
        env_vars_commented = env_lines,
    )


# ── 5. Master generator ────────────────────────────────────────
def generate_project(manifest: dict, tag_results: list = None, output_name: Optional[str] = None) -> dict:
    """
    Master function. Takes manifest + optional tag_results.
    Generates and writes all project files to disk.
    Returns summary dict.

    `output_name` selects the project directory under WORKSPACE_ROOT. It
    must match PROJECT_SLUG_RE. Callers that serve more than one tenant
    (e.g. the Boom generate stage) must pass a unique name such as a run id;
    if omitted, the directory is the slugified business name — the
    historical behavior, under which two projects with the same business
    name share (and overwrite) one directory.

    Every write is contained to that directory (see file_writer.py); a
    manifest value that would escape it is skipped and listed in the
    summary's `skipped_unsafe`.
    """
    business_name = manifest.get("business_name", "myapp")
    if output_name is None:
        output_name = slugify(str(business_name), default="myapp")[:100].strip("-") or "myapp"
    elif not PROJECT_SLUG_RE.match(output_name):
        raise ValueError(f"Invalid output_name: {output_name!r}")
    workspace_root = get_settings().workspace_root
    output_dir     = str(safe_join(workspace_root, output_name))

    print(f"\n  Generating project: {business_name}")
    print(f"  Output directory:   {output_dir}\n")

    all_files = {}
    skipped: List[dict] = []

    # 1. Prisma schema
    print("  [1/4] Generating Prisma schema...")
    schema = generate_prisma_schema(manifest, skipped)
    all_files["prisma/schema.prisma"] = schema

    # 2. API routes
    print("\n  [2/4] Generating API routes...")
    api_files = generate_api_routes(manifest, skipped)
    all_files.update(api_files)

    # 3. React components
    print("\n  [3/4] Generating React components...")
    component_files = generate_components(manifest, tag_results, skipped)
    all_files.update(component_files)

    # 4. env.example
    print("\n  [4/4] Generating .env.example...")
    all_files[".env.example"] = generate_env_example(manifest, skipped)
    print("    ✓ .env.example")

    if skipped:
        print(f"\n  ! Skipped {len(skipped)} unsafe manifest value(s)")

    # Write everything to disk
    print("\n  Writing files to disk...")
    written = write_project(output_dir, all_files, workspace_root=workspace_root)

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
        "skipped_unsafe":  skipped,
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
