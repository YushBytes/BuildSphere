# ADR-010: Retire the legacy LaunchPad pipeline and synchronous AI endpoints

- **Status:** Accepted (2026-12-03). This was a product-owner decision.
- **Context:** The original LaunchPad modules were not part of the BuildSphere product (intent parser, Figma tag classifier, code generator, self-healer, business advisor), and neither was the fixed four-stage Boom pipeline. They used workspace paths derived from business names (collision and path risks, Phase 2.5 finding S3), ran LLM calls synchronously in the API process, and bypassed any budget.

## Decision

- **Delete the legacy modules and their tests:** `src/advisor`, `src/code_generator`, `src/self_healer`, `src/figma_classifier`, `src/intent_parser`, the old Boom stages, queue, state machine and workers. The blueprint catalog moves to `src/platform/registry/catalog.py`.
- **Keep the routes as explicit `410 Gone`** (`src/platform/api/retired.py`). The response carries a stable `code: endpoint_retired` and, where one exists, the `replacement`. This applies to:
  - `/parse-intent`, `/classify-tag(s)`, `/generate-project`, `/heal-project`, `/advise-business`;
  - job and run creation, and legacy run cancellation;
  - in Phase 3, the synchronous Intelligence `…/{kind}/generate` and `…/clarifications/generate`. Their replacement is `POST /v1/projects/{id}/intelligence/brief-runs`.
- **Keep legacy history readable:** the `boom_runs`, `boom_stages`, `boom_events` and jobs tables stay, with read-only list, get and SSE replay. No backfill is needed and no data is deleted.
- **Workspaces** are rebuilt as `orgs/<org>/projects/<project>/runs/<run>`, using validated lowercase UUIDs only. Writes are atomic and refuse symlinked or hard-linked targets.
- **Request bodies** are limited globally (`MAX_REQUEST_BYTES`, default 1 MiB, for declared and streamed bodies alike), returning `413`.

## Consequences

- Clients of the old endpoints get a clear error and a migration target instead of a silent 404.
- Every LLM call in the system now runs through the metered client (ADR-008), and generation runs off the API process (ADR-007).
