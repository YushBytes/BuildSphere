import json
import logging
import re
from pydantic import BaseModel, ValidationError
from typing import List, Optional
from .tag_blueprints import TAG_BLUEPRINTS, FEW_SHOT_EXAMPLES
from src.llm import LLMClient, get_llm_client

logger = logging.getLogger("buildsphere.figma_classifier")


# ── Output schema ──────────────────────────────────────────────
class TagResult(BaseModel):
    tag:            str
    component:      str
    plugin:         str
    backend_action: str
    api_route:      str
    db_table:       str
    props:          List[str]
    description:    str
    confidence:     str   # "exact", "inferred", or "unknown"


# ── System prompt ──────────────────────────────────────────────
SYSTEM_PROMPT = """You are the Figma Tag Classifier for LaunchPad AI.

Your job: read a Figma layer tag name and return a JSON object describing
exactly what React component to build and what backend it connects to.

Available plugins: google_auth, subscription, inventory, 
class_scheduler, waiver_signature, email_alerts, booking

Here are example tag → component mappings to learn the pattern:

{examples}

Rules:
1. Return ONLY raw JSON. No markdown, no ```json fences, no explanation.
2. If the tag exactly matches a known pattern, set confidence = "exact"
3. If you are inferring from a similar pattern, set confidence = "inferred"  
4. If completely unknown, set confidence = "unknown" and use best guess
5. props must be a list of strings — actual React prop names, camelCase
6. backend_action must be a verb_noun snake_case string
7. component must be PascalCase React component name

Return EXACTLY this JSON structure:
{{
  "tag":            "the original tag string",
  "component":      "PascalCaseComponentName",
  "plugin":         "plugin_name",
  "backend_action": "verb_noun_action",
  "api_route":      "/api/route",
  "db_table":       "table_name",
  "props":          ["prop1", "prop2"],
  "description":    "one line description",
  "confidence":     "exact|inferred|unknown"
}}"""


# ── Main classifier function ───────────────────────────────────
def classify_tag(tag: str, llm_client: Optional[LLMClient] = None) -> dict:
    """
    Takes a Figma layer tag string like '#PricingTier[Premium]'
    Returns a full component blueprint dict.
    """

    # Step 1: Check exact match in blueprints first (no API call needed)
    if tag in TAG_BLUEPRINTS:
        result = TAG_BLUEPRINTS[tag].copy()
        result["tag"]        = tag
        result["confidence"] = "exact"
        validated = TagResult(**result)
        return validated.model_dump()

    # Step 2: Ask Gemini for unknown or custom tags
    llm_client = llm_client or get_llm_client()
    examples_str = json.dumps(FEW_SHOT_EXAMPLES, indent=2)
    prompt = SYSTEM_PROMPT.format(examples=examples_str)
    prompt += f"\n\nClassify this Figma tag: {tag}"

    raw_text = llm_client.generate(prompt).strip()

    # Strip markdown fences if Gemini adds them
    raw_text = re.sub(r"^```(?:json)?", "", raw_text).strip()
    raw_text = re.sub(r"```$",          "", raw_text).strip()

    # Parse JSON
    try:
        result = json.loads(raw_text)
    except json.JSONDecodeError:
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)
        if json_match:
            result = json.loads(json_match.group())
        else:
            logger.warning("LLM returned non-JSON output for a tag (%d chars)", len(raw_text))
            raise ValueError("LLM returned non-JSON output for the Figma tag.")

    if not isinstance(result, dict):
        raise ValueError("LLM returned JSON that is not an object for the Figma tag.")

    # Validate
    try:
        validated = TagResult(**result)
    except ValidationError as e:
        fields = sorted({".".join(str(p) for p in err["loc"]) for err in e.errors()})
        raise ValueError(f"Tag result failed validation (fields: {', '.join(fields)}).") from None

    return validated.model_dump()


# ── Batch classifier ───────────────────────────────────────────
def classify_tags(tags: List[str], llm_client: Optional[LLMClient] = None) -> List[dict]:
    """
    Classify a full list of Figma tags at once.
    Returns list of component blueprints.
    """
    results = []
    for tag in tags:
        try:
            result = classify_tag(tag, llm_client=llm_client)
            results.append(result)
        except Exception as e:
            # Don't crash the whole batch — log and continue
            results.append({
                "tag":        tag,
                "error":      str(e),
                "confidence": "failed"
            })
    return results


# ── Full Figma file classifier ─────────────────────────────────
def classify_figma_file(tags: List[str], llm_client: Optional[LLMClient] = None) -> dict:
    """
    Takes all tags from a Figma file.
    Returns a complete mapping ready for the Frontend Layout Compiler.
    """
    results     = classify_tags(tags, llm_client=llm_client)
    exact       = [r for r in results if r.get("confidence") == "exact"]
    inferred    = [r for r in results if r.get("confidence") == "inferred"]
    unknown     = [r for r in results if r.get("confidence") == "unknown"]
    failed      = [r for r in results if r.get("confidence") == "failed"]

    return {
        "total_tags":     len(tags),
        "exact_matches":  len(exact),
        "inferred":       len(inferred),
        "unknown":        len(unknown),
        "failed":         len(failed),
        "components":     results,
        "plugins_needed": list(set(
            r["plugin"] for r in results
            if "plugin" in r and r.get("confidence") != "failed"
        ))
    }
