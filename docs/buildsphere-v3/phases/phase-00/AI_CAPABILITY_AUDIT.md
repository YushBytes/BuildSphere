# Existing AI capability audit

| Capability | Source evidence | Current classification | V3 action |
|---|---|---|---|
| Provider abstraction | `src/llm/base.py` structured/streaming request/response and usage; `factory.py` | Implemented; real factory selection is Gemini only, plus dev fake | Preserve interface; add local adapter and explicit capability metadata in Phase 1 |
| Metering / retries | `src/llm/metering.py`, retry/budget infrastructure, `tests/usage` | Implemented; retries charged per attempt, bounded run/task use | Preserve cost controls and add local resource accounting |
| Structured output | Intelligence contracts/validation; agent tool input/output models | Implemented; validation does not establish model truth | Validate graph/source references and inference provenance |
| Grounded Copilot | `src/workflows/copilot.py`, `src/project_intel/assistance.py::search_evidence`, `source.py::excerpt` | Partial; bounded graph/name lookup and up to three source excerpts, not embedding retrieval | Reuse scoped lookup; extend functionality-aware retrieval and rejection tests |
| Context/privacy | Copilot history migration/API and decision journal | Implemented in V2; human notes explicitly untrusted; live AI quality not tested | One version-aware guide; explicit transcript and memory controls |
| Tool orchestration | `src/agents/registry.py::ToolRegistry`, contracts/runtime | Implemented policy bounds and approval metadata; configured model behavior unverified | Controlled navigation and explicit test/execute permissions |
| Repository semantics | Python AST; regex JS/TS/SQL; graph evidence | Deterministic/heuristic mix; not comprehensive semantic understanding | Parser support declarations, provenance and abstention |
| Evaluation | `src/bench/service.py`, dataset/evaluators; scripted smoke | Reproducibility observed, 29/31 per run; no real-model quality measurement | Extend pinned datasets for grounding, versions and local inference |
| Local LLM/embedding/speech | No adapter selected by current factory | Missing as application integration; installed Ollama models are host tools | Plan Phase 1 inference; Phase 9 voice; do not infer quality from availability |

The Copilot system instruction explicitly treats source, history and decisions as untrusted, but prompt text alone is not a prompt-injection boundary. Search and source access verify selected project/snapshot; citation arrays are built from supplied sources, not proof every sentence is entailed. Adversarial grounding and cross-feature evidence validation remain necessary.

No external AI request was executed. Runtime used an empty model key and deterministic analysis. Test provider adapters use fake SDK clients and injected transports; scripted benchmark replies are not human-reviewed intelligence. Real existing AI behavior depends on external Gemini configuration. [AI architecture](../../AI_ARCHITECTURE.md) describes the local-first proposal and license sources; [hardware](HARDWARE_ASSESSMENT.md) records existing model metadata without inference.
