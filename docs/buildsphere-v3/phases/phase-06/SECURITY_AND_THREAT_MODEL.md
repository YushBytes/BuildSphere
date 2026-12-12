# Security and threat model

All project routes retain service-key and authorized-user dependencies. Snapshot/analysis checks bind organization and project; artifact reads also check metadata and bytes. Workers reauthorize active requesters, and cancellation is limited to initiators or administrators. Invalid selected versions never silently fall back to another version. Legacy Copilot entry on Understand/Learn requires an explicit analysis; the global button focuses this experience's pinned source question.

Stored explanations are untrusted persisted data: the API validates their schema, proof scope and claim citations before exposing them. Teaching cache keys include actor/project scope, immutable version/analysis, engine/schema/prompt/index/model identities, objective, task/depth/topic/step/question and full retrieved proof identity/bytes. Cross-version evidence cannot be reused.

Imported content remains data. No imported commands, dependencies or tests are executed. Source exclusions, secret detection/redaction, hash verification, queue bounds, loopback-only model service and non-tool inference remain intact. Prompt/output guards address checked examples and are not a complete semantic security boundary. No production authentication requirement was removed.

External Auth0, GitHub/Google sign-in, passwordless email, recovery and external abuse controls remain mandatory unverified release requirements under the owner's Phase 3 decision. Local review uses explicitly warned development identity. Private GitHub credentials, comprehensive source/CAS erasure, full production operational checks and their prior release gates remain outstanding. No external provider was configured.

Review fault controls and SQL-query counting exist only in ignored local harness files; they are not product routes. Controlled model-unavailability uses a closed loopback port in owned processes, without stopping the owner's Ollama service.
