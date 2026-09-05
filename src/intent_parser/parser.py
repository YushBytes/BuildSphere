import os
import json
import re
import google.generativeai as genai
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError
from typing import List
from .blueprints import PLUGIN_BLUEPRINTS

load_dotenv()

# Configure Gemini client once at module load
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
model = genai.GenerativeModel("gemini-2.5-flash")

# ── Pydantic schema for output validation ──────────────────────────────────────
class PluginManifest(BaseModel):
    business_type:  str
    business_name:  str
    plugins:        List[str]
    db_tables:      List[str]
    ui_components:  List[str]
    api_routes:     List[str]
    env_vars:       List[str]


# ── System prompt ──────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an expert business analyst for LaunchPad AI.
LaunchPad is a platform that auto-builds web applications for non-technical entrepreneurs.

Your job: read a user's business description and return a structured JSON plugin manifest.

Available plugins (use ONLY these exact names):
- subscription       → Stripe billing, pricing tiers
- google_auth        → Google OAuth login (ALWAYS include this)
- class_scheduler    → Bookable classes or sessions
- inventory          → Product stock management
- waiver_signature   → Digital liability waivers
- email_alerts       → Transactional emails via SendGrid
- booking            → Appointment / table reservation

STRICT RULES:
1. Return ONLY raw JSON. No markdown, no ```json fences, no explanation text whatsoever.
2. Always include "google_auth" in plugins — every app needs authentication.
3. business_type must be exactly one of: gym, ecommerce, saas, restaurant, consulting, blog, other
4. business_name: infer a short name from the description if not given.
5. Only list db_tables, ui_components, api_routes, env_vars for the plugins you selected.

Return EXACTLY this JSON structure:
{
  "business_type": "string",
  "business_name": "string",
  "plugins": ["plugin1", "plugin2"],
  "db_tables": ["table1", "table2"],
  "ui_components": ["Component1", "Component2"],
  "api_routes": ["/api/route1"],
  "env_vars": ["VAR_NAME"]
}"""


# ── Main function ──────────────────────────────────────────────────────────────
def parse_intent(user_input: str) -> dict:
    """
    Takes a plain-English business description.
    Returns a validated + enriched plugin manifest dict.
    """

    prompt = f"{SYSTEM_PROMPT}\n\nBusiness description: {user_input}"

    response = model.generate_content(prompt)
    raw_text = response.text.strip()

    # Strip markdown fences if Gemini adds them despite instructions
    raw_text = re.sub(r"^```(?:json)?", "", raw_text).strip()
    raw_text = re.sub(r"```$", "", raw_text).strip()

    # Parse JSON
    try:
        manifest = json.loads(raw_text)
    except json.JSONDecodeError:
        # Last resort: find the first {...} block in the response
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
        if json_match:
            manifest = json.loads(json_match.group())
        else:
            raise ValueError(
                f"Gemini returned non-JSON output:\n{raw_text}"
            )

    # Enrich with full blueprint data
    manifest = _enrich_manifest(manifest)

    # Validate structure with Pydantic
    try:
        validated = PluginManifest(**manifest)
    except ValidationError as e:
        raise ValueError(f"Manifest failed validation:\n{e}")

    return validated.model_dump()


# ── Enrichment helper ──────────────────────────────────────────────────────────
def _enrich_manifest(manifest: dict) -> dict:
    """
    Merges full blueprint data (tables, components, routes, env vars)
    for every selected plugin into the manifest.
    Gemini might miss some — this guarantees completeness.
    """
    all_tables     = set(manifest.get("db_tables", []))
    all_components = set(manifest.get("ui_components", []))
    all_routes     = set(manifest.get("api_routes", []))
    all_env_vars   = set(manifest.get("env_vars", []))

    for plugin_name in manifest.get("plugins", []):
        if plugin_name in PLUGIN_BLUEPRINTS:
            bp = PLUGIN_BLUEPRINTS[plugin_name]
            all_tables.update(bp["db_tables"])
            all_components.update(bp["ui_components"])
            all_routes.update(bp["api_routes"])
            all_env_vars.update(bp["env_vars"])

    manifest["db_tables"]     = sorted(list(all_tables))
    manifest["ui_components"] = sorted(list(all_components))
    manifest["api_routes"]    = sorted(list(all_routes))
    manifest["env_vars"]      = sorted(list(all_env_vars))

    return manifest
