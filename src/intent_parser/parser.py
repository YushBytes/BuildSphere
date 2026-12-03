import json
import logging
import re
from pydantic import BaseModel, ValidationError, field_validator
from typing import List, Optional
from .blueprints import PLUGIN_BLUEPRINTS, VALID_PLUGINS, VALID_BUSINESS_TYPES
from src.llm import LLMClient, get_llm_client

logger = logging.getLogger("buildsphere.intent_parser")

# ── Pydantic schema for output validation ──────────────────────────────────────
class PluginManifest(BaseModel):
    business_type:  str
    business_name:  str
    plugins:        List[str]
    db_tables:      List[str]
    ui_components:  List[str]
    api_routes:     List[str]
    env_vars:       List[str]

    @field_validator("business_type")
    @classmethod
    def validate_business_type(cls, v):
        v = v.lower().strip()
        return v if v in VALID_BUSINESS_TYPES else "other"

    @field_validator("plugins")
    @classmethod
    def validate_plugins(cls, v):
        return _normalize_plugins(v)

    @field_validator("db_tables", "ui_components", "api_routes", "env_vars")
    @classmethod
    def clean_list(cls, v):
        return [item.strip() for item in v if item.strip()]


def _normalize_plugins(plugins: List[str]) -> List[str]:
    """
    Lowercases/dedupes plugin names, drops anything not in VALID_PLUGINS,
    and guarantees "google_auth" is always present — every generated app
    needs authentication, regardless of what the LLM returned.
    """
    clean = [p.lower().strip() for p in plugins if p.strip()]
    clean = [p for p in clean if p in VALID_PLUGINS]
    if "google_auth" not in clean:
        clean.insert(0, "google_auth")
    return list(dict.fromkeys(clean))


# ── System prompt ──────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an expert business analyst for BuildSphere.
BuildSphere is a platform that auto-builds web applications for non-technical entrepreneurs.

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
def parse_intent(user_input: str, llm_client: Optional[LLMClient] = None) -> dict:
    """
    Takes a plain-English business description.
    Returns a validated + enriched plugin manifest dict.
    """
    llm_client = llm_client or get_llm_client()

    prompt = f"{SYSTEM_PROMPT}\n\nBusiness description: {user_input}"

    raw_text = llm_client.generate(prompt).strip()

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
            # Never put raw model output in the exception: it is persisted in
            # job/stage error fields and returned by the API.
            logger.warning("LLM returned non-JSON output (%d chars)", len(raw_text))
            raise ValueError("LLM returned non-JSON output for the intent manifest.")

    if not isinstance(manifest, dict):
        raise ValueError("LLM returned JSON that is not an object for the intent manifest.")

    # Enforce the google_auth invariant before enrichment so its blueprint
    # data (users/sessions tables, login components, ...) is always pulled in.
    manifest["plugins"] = _normalize_plugins(manifest.get("plugins", []))

    # Enrich with full blueprint data
    manifest = _enrich_manifest(manifest)

    # Validate structure with Pydantic
    try:
        validated = PluginManifest(**manifest)
    except ValidationError as e:
        fields = sorted({".".join(str(p) for p in err["loc"]) for err in e.errors()})
        raise ValueError(f"Manifest failed validation (fields: {', '.join(fields)}).") from None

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
