# AI generation and validation

Phase 6 extends the existing `local_source_explanation@1` Boom workflow and loopback Ollama adapter. The approved installed Qwen model/digest is checked by the adapter; no paid API is mandatory. Requests carry version, analysis, selected symbol, purpose, depth, optional topic and step. User actions initiate inference; navigation alone does not.

The worker reauthorizes the actor and project before retrieval, releases database reads before inference, uses the existing local concurrency slot and propagates cancellation. Structured output permits at most four short claims with one to three retrieved citation keys each, plus bounded uncertainty. Invalid JSON, foreign citations, sensitive input, unsupported operational assertions and unsupported teaching anchors fail closed. Stored results are revalidated against run scope on read and compatible-cache reuse.

System instructions treat source and questions as untrusted data. Repository instructions grant no permissions. Models receive no tools or execution authority. Prompt 4 explicitly distinguishes manifests from installed software, tests from live traffic, examples from application implementation and code shape from design motives. Narrow runtime-observation questions return an honest deterministic unknown. These guards are deliberately limited patterns and do not prove universal hallucination or injection prevention.

Real-model evaluation and controlled validator evaluation are separate: see [AI quality](AI_QUALITY_EVALUATION.md). Nonstreaming inference exposes completion time and token/byte usage, not measured time to first token.
