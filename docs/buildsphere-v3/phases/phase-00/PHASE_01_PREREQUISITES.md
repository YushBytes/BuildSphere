# Phase 1 recommendation — planning only

**Do not implement until the owner reviews Phase 0, approves the Phase 1 specification and supplies a phase-specific implementation prompt.** No production code or schema was generated for Phase 1.

## Recommended ordering and reuse

1. Approve immutable project/version context, evidence categories and source citation schemas. Reuse `RepositorySnapshot`, `SnapshotFile`, artifact/blob hashes, graph identifiers and existing Pydantic contracts. New envelopes must represent source, runtime, test, inference, contradictions and unknowns explicitly.
2. Approve account ownership compatibility and deletion semantics. Reuse identity resolver, session/auth services, organization/project access guards, SQLAlchemy/Alembic and backup tests. Design additive ownership mapping; do not remove tenant isolation or assign shared projects arbitrarily.
3. Define application capabilities and context resolution for account → projects → immutable versions. Include website-only/API-only limitations and no-repository evidence. Reject mismatched project/version/evidence IDs at API/job/retrieval boundaries.
4. Add the future local provider capability contract, structured outputs, local-only endpoint enforcement, no cloud fallback, context/time limits and cancellation. Preserve metering/retry interfaces and fake providers. Evaluate installed quantized ~4B model first; do not adopt model quality by assumption.
5. Adapt deterministic parser/source/graph indexing and bounded retrieval into one foundation. Version indexes by source/analyzer/model; declare heuristic/unsupported languages. Local embedding choice follows measured retrieval need and license review.
6. Reuse Boom persisted jobs, leases/events, idempotency, retries and worker heartbeats. Add resource scheduling/backpressure, bounded concurrency and memory-aware loading. Persist genuine progress and resume/cancel states; never synthesize percentages.
7. Extend Bench with pinned source-grounding, schema validity, prompt injection, cross-owner/stale-version rejection, resource/cancellation and retrieval evaluations. Keep scripted harness checks separate from configured model quality.
8. Demonstrate a small real vertical slice using authorized owned source: shared context → static evidence → local validated explanation → visible citations and honest unavailable states. The complete Phase 1 spec must define the frontend integration needed; do not postpone all UI to later backend phases.

## Decisions requiring product-owner approval

Account mapping for existing shared organizations; evidence/finding schema and retention; model/provider and initial quality thresholds; CPU/AMD resource policy; initial language/parser support; whether/how future V3 CI triggers are enabled; acceptance dataset and budgets. Phase 2 visual concepts remain separate approval.

## Initial acceptance criteria for the future specification

- No mandatory external AI or paid service; offline/local startup and explicit capability status.
- Source citations resolve exact snapshot/hash/path/line ranges; archives never invent commit identity.
- Cross-account, cross-project and cross-version attempts are rejected in APIs, retrieval and jobs.
- Invalid model JSON/actions/citations fail closed; untrusted instructions cannot grant permissions.
- Shared context survives navigation and resumable jobs; cancelled/stale tasks cannot publish current results.
- Disposable SQLite and PostgreSQL migration/rollback tests preserve old records and isolation.
- Local model evaluation records exact digest/settings, evidence correctness, abstention, latency and memory; no arbitrary product quality scores.
- Basic working frontend/API/AI integration and browser evidence are demonstrated with real source and labelled limitations.
- Tests, security, accessibility, performance, docs and exact-commit CI status are recorded honestly.

Potential blockers: final Phase 0 review, unresolved local test limitations, real-auth configuration, disk/RAM budgets, AMD acceleration uncertainty and ownership ambiguity. None authorizes silently enabling execution or beginning Phase 1 now. Dedicated preview isolation is a Phase 10 gate, not a reason to execute untrusted code during foundation planning.

## Mandatory frontend quality prerequisite

Before any authorized Phase 1 user-facing slice, apply the [Frontend Quality Standard](../../FRONTEND_QUALITY_STANDARD.md), review available approved concepts, research feature-relevant references and relevant installed skills, and include the [frontend quality acceptance checklist](../FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md) in Phase 1 documentation. Actual context/evidence/backend/local-AI behavior must drive the interface; do not use a generic dashboard or hardcoded outputs. Browser, screenshot, interaction, responsive, accessibility, measured graphical performance and owner visual-review evidence are required for applicable completion. Phase 2's full original visual-concept approval remains separate. This is a planning prerequisite, not Phase 1 implementation permission.

Use the [installed model/disk/backend inventory and evaluation methodology](LOCAL_AI_MODEL_INVENTORY.md) and [actual installed skill locations](FRONTEND_SKILL_CATALOG.md) when drafting the future specification. Pin model digests, short context, corpus and evaluator settings; prove actual backend/device use before claiming GPU acceleration. ROCm/Vulkan directories do not establish RX 5500M support. Review third-party skill source, permissions and licensing before installation. The initial model-quality evaluation, acceptance thresholds, ownership migration and all production code remain future work requiring explicit approval.
