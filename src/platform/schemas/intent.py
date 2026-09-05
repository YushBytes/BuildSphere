"""
The stable internal representation of a parsed business intent.

Deliberately NOT a new schema — the existing intent parser already
validates and enriches its output through `PluginManifest`
(src/intent_parser/parser.py). Re-exporting it here gives the platform a
single, stable name for "the plugin manifest contract" without maintaining
a second copy that could drift from the parser's actual output shape.
"""
from src.intent_parser.parser import PluginManifest as IntentManifest

__all__ = ["IntentManifest"]
