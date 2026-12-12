# Shared local intelligence

X-Ray exports and reuses the existing SourceInspector. Selection and graph navigation do not automatically generate model answers. A user submits a source or relationship question explicitly. Availability checks, saved compatible explanations, durable Boom jobs, cancellation, citations and local-provider errors remain shared with Phase 6.

Optional `relationship_id` is validated server-side against the immutable analysis and selected endpoint. Actual edge metadata and resolvable call-site/manifest/declaration evidence enter the same bounded explanation prompt. The 4,800-byte input budget includes relationship context; sensitive content is rejected. Prompt version 5 invalidates incompatible prior cache identities. The request fingerprint includes relationship ID, source version, analysis, producer, model/digest, question and verified evidence.

The existing local Qwen 3.5 4B provider is used; no additional AI service or graph store is created. A semaphore preserves the local inference concurrency limit. Source evidence remains usable when the model is unavailable. Cancellation is cooperative: requesting cancellation does not prove instantaneous termination of an already-blocking model request. Non-streaming generation does not supply measured time-to-first-token.

Actual real-project evaluation records are documented in [graph and AI evaluation](GRAPH_AND_AI_EVALUATION.md). Deterministic graph correctness and model answer quality are assessed separately. No model output is relabeled a verified runtime observation.
