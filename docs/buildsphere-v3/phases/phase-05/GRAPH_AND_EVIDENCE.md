# Phase 5 graph and evidence

The existing graph and Phase 1 semantic/evidence contracts remain the shared foundation. Added JS/TS entity kinds include interface, enum, type and constant, alongside existing file/module/component/directory/function/class/dependency/endpoint entities. Stable IDs, source version and analysis identity prevent cross-snapshot mixing. Existing limits remain 20,000 nodes and 60,000 edges; truncation is explicit.

| Relationship | Evidence requirement |
|---|---|
| CONTAINS | Actual inventory/source containment |
| IMPORTS | A uniquely resolved included module and source import line |
| CALLS | Supported conservative lexical/imported resolution, source call line; runtime dispatch unverified |
| DEPENDS_ON | Actual manifest declaration or existing derived dependency relation |
| EXPOSES | Extracted route/specification declaration, never a successful endpoint test |
| IMPLEMENTS | Supported handler, inheritance/interface or existing implementation evidence |
| READS_FROM / WRITES_TO / REFERENCES / RELATED_TO | Existing supported source/ORM/derived evidence; no decorative graph connections |

Tree-sitter relationships carry `method=tree_sitter` and an explicit basis. Python AST, heuristic SQL, manifests and derived architecture retain distinct provenance. Static intermediate artifacts record parser runtime/version; pinned grammars are documented in the dependency manifest and language matrix. Source ranges refer to actual normalized immutable paths. Displayed signatures may redact detected credential patterns; source bytes/checksums are not rewritten.

The source evidence API independently checks project/version authorization, file content status, bounded size, content hash and detected sensitive content. Preview has a 256 KiB per-file limit even where ingestion permits a larger file. Evidence is obtained for the selected source version, not silently from the latest snapshot. Local Qwen interpretations use existing checked citations and remain labeled AI interpretations; deterministic graph extraction never requires a model.

The existing Observatory consumes the same shared persisted semantics. Directory districts and previews derive from real included paths. The acquisition screen does not simulate live graph growth or run a competing continuous GPU scene. Dynamic call graphs, complete compiler semantics and all runtime endpoint prefixes remain outside the supported static scope.
