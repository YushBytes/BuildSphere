# Phase 2: BuildSphere Intelligence (completed)

**Goal:** transform a raw software idea into a structured, versioned, traceable specification that Boom Engine can later consume.

Architecture: [`../architecture/intelligence-architecture.md`](../architecture/intelligence-architecture.md). API: [`../api/intelligence-api.md`](../api/intelligence-api.md). Decisions: ADR-003 to ADR-006.

## Delivered

| Area | Implementation |
|---|---|
| Provider layer | `google-generativeai` (end of support) replaced by `google-genai` 3.7.0 behind `LLMClient.complete()`: structured requests, usage metadata, timeouts, bounded retries, normalized errors, factory (`LLM_PROVIDER`) |
| A. Idea intake | Partial input accepted; size and type validation; immutable revisions |
| B. Requirements | Roles, features, FR/NFR/BR/CON requirements, user stories, assumptions, dependencies, risks, acceptance criteria; stable ids; origin and confidence; verified explicit excerpts; user edits as versions |
| C. Clarification | Deterministic rules + model questions; dedupe; answer history; dismissal; answers feed later prompts; blocking questions gate planning |
| D. SRS | 21 sections; requirement sections assembled deterministically; versioned; Markdown export |
| E. Feasibility | Seven dimensions; evidence vs estimate; ranged effort with assumptions only |
| F. Technology | Ten categories with rationale, trade-offs, alternatives and linked requirements |
| G. Architecture | Components, flows, integrations, data model, API and security boundaries, deployment, decisions; Mermaid diagram derived from the spec |
| H. Boom contract | `ProjectSpecification` v1 (published JSON Schema, version negotiation), readiness validation, snapshots, `src/boom/specification_intake.py` |
| Persistence | Migration `7c3d9e4a1f20`: idea revisions, versioned artifacts with provenance, clarification questions and answers |
| API | 15 routes under `/v1/projects/{project_id}/intelligence` with platform authorization and safe error mapping |
| Infrastructure | `docker-compose.yml` (PostgreSQL, migrate, API, worker); image now runs migrations and has a healthcheck |
| Quality gates | ruff baseline (repo) + strict profile and formatter (new code), mypy (new code), pip-audit, Docker build in CI; pytest upgraded to 9.0.3 (PYSEC-2026-1845) |

## Acceptance criteria

| # | Criterion | Evidence |
|---|---|---|
| 1 | Idea can be submitted | `test_full_workflow_over_http`; live Docker smoke test (201) |
| 2 | Original idea persisted | `test_idea_revisions_preserve_the_original_input` |
| 3 | Structured requirements generated | `test_full_workflow_*`; one live Gemini call validated on the first attempt |
| 4 | Requirements traceable | `based_on`/`idea_revision`/origin tests; `test_unverifiable_explicit_origin_is_relabeled_inferred` |
| 5 | Ambiguities identified | `test_deterministic_modules.py` (rules), `test_clarifications_combine_rules_and_llm_without_duplicates` |
| 6 | Clarification answers stored | `test_answer_history_is_preserved_and_dismissal_is_recorded` |
| 7 | SRS generated and versioned | `test_srs_versions_are_retrievable`, Markdown 21-section test |
| 8 | Feasibility generated | Workflow tests; contract tests for all dimensions |
| 9 | Technology recommendations with rationale | Contract requires rationale and trade-offs; workflow tests |
| 10 | Architecture specification generated | Workflow tests; Mermaid tests |
| 11 | Output schemas validated | `test_contracts.py`, `test_engine.py` |
| 12 | Validated against the Boom contract | `test_full_workflow_produces_a_ready_specification_that_boom_accepts`; `test_validation_and_boom_contract.py` |
| 13 | Tenant/authorization boundaries tested | `test_other_organizations_cannot_read_or_write`, `test_api_key_is_required` |
| 14 | Migrations work | Alembic round trip (PG + SQLite); `test_intelligence_tables_round_trip_on_migrated_schema`; Docker `migrate` |
| 15 | Suite runs without live credentials | Deterministic `ScriptedLLM`; conftest forces a fake key; CI has no key |
| 16 | API documentation updated | `docs/api/intelligence-api.md`, OpenAPI at `/docs` |
| 17 | Repository documentation updated | README, CONTRIBUTING, `docs/` |
| 18 | GitHub `main` contains the implementation | Pushed; CI green (see `PHASE_STATUS.md`) |

## Test evidence (commit `51e137d`, local and GitHub Actions)

| Check | Result |
|---|---|
| Suite, SQLite | **438 passed, 2 skipped** (Postgres-only tests) |
| Suite, PostgreSQL 16 | **443 passed** |
| Intelligence + provider tests | 142 collected: 115 in `tests/intelligence` (contracts, engine, rules, SRS/Mermaid, validation, Boom contract, service, API) + 27 provider-adapter tests; plus the Alembic-built-schema round trip in `tests/platform/test_migrated_schema.py` |
| Alembic | upgrade → check (no drift) → downgrade → upgrade on PostgreSQL 16 and SQLite |
| ruff | baseline: all checks passed; strict (new code): all checks passed; format: 33 files formatted |
| mypy | no issues in 22 source files |
| pip-audit | no known vulnerabilities |
| Docker | image built; compose stack healthy; Intelligence API verified in-container |

## Known limitations

- **No frontend.** The repository has no UI. Intelligence is API-only, so the UX goals (editable outputs, version history views) are served by the API, not a UI.
- **Live provider coverage is thin.** All automated tests use deterministic doubles. One live Gemini call (requirements extraction, during the Docker verification) succeeded and validated on the first attempt. Output *quality* is not evaluated, and there is no evaluation dataset.
- Native Gemini JSON-schema enforcement is opt-in and unverified.
- Generation runs synchronously inside the HTTP request. Moving it onto Boom stages is Phase 3.
- Only the Gemini adapter exists.
- Phase 1's deferred security items (real authentication, vault, member management) still apply.
