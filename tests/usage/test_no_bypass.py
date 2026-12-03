"""Guards against unmetered provider access (ADR-008)."""

import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[2] / "src"
# Only these modules may obtain the raw provider; both wrap it in MeteredLLMClient.
ALLOWED = {"llm/factory.py", "llm/__init__.py", "intelligence/service.py", "workflows/intelligence.py"}


def _uses(tree, names):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name in names for a in node.names):
            return True
        if isinstance(node, ast.Name | ast.Attribute) and getattr(node, "id", getattr(node, "attr", None)) in names:
            return True
    return False


def test_raw_provider_is_only_reachable_from_metered_call_sites():
    offenders = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        if rel in ALLOWED or rel.startswith("llm/") and rel.endswith("_provider.py"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if _uses(tree, {"get_provider", "GeminiProvider", "genai"}):
            offenders.append(rel)
    assert offenders == []


def test_intelligence_service_wraps_every_generation():
    text = (SRC / "intelligence/service.py").read_text(encoding="utf-8")
    assert "llm or self._llm_factory()" in text and text.count("llm or self._llm_factory()") == 1
    assert "self._client(project, actor, llm)" in text
