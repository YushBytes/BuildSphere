# BuildSphere Architecture and Roadmap

BuildSphere is an AI-powered **software engineering and delivery platform**.
It is not meant to be another prompt-to-code generator: its purpose is to
understand, plan, build, manage, validate, repair and deliver software
through controlled, observable engineering workflows.

This document is the agreed target architecture and phase plan. Current,
evidence-backed status: [`PHASE_STATUS.md`](PHASE_STATUS.md).

## The eight systems

| # | System | Responsibility |
|---|---|---|
| 1 | **BuildSphere Intelligence** | Understand ideas, requirements, ambiguity, constraints and intended outcomes; produce structured requirements, specifications and architecture inputs. |
| 2 | **Project Intelligence** | Understand existing repositories: ingestion, codebase analysis, dependency mapping, architecture reconstruction, API/database understanding, technical debt and security analysis, documentation, and **Project X-Ray** (interactive 3D project/dependency visualization). |
| 3 | **Boom Engine** | Central orchestration: execution plans, tasks/stages, dependencies, scheduling, agent assignment, retries, events, approvals, cancellation, budgets, execution history, observability. |
| 4 | **Agent Runtime** | Controlled environment for specialist engineering agents: provider-independent model adapters, roles, tool permissions, context management, memory, cost limits, streaming, human approvals. No needless micro-agents. |
| 5 | **Assembly Sandbox** | Isolated environment to generate and modify software: scaffolding, frontend/backend generation, database integration, dependency installation, builds, previews, resource limits, workspace isolation, cleanup. |
| 6 | **Quality Guardian** | Evidence-based verification: tests, type checking, linting, builds, API correctness, migrations, security, dependency vulnerabilities, secrets, accessibility, performance, architecture constraints. |
| 7 | **Recovery Engine** | Diagnose and recover from supported failures: capture, diagnosis, repair planning, isolated changes, regression tests, revalidation, rollback, bounded retries, cost and permission limits. |
| 8 | **Delivery Platform** | Credentials, service integrations, database provisioning, hosting, preview and production deployments, domains, environment configuration, rollbacks, monitoring, delivery history. |

Quality Guardian and Recovery Engine form a **controlled feedback loop**
(validate → diagnose → repair → revalidate), bounded by retry, cost and
permission limits and orchestrated by Boom.

### Workflows

- **New project:** Idea → Requirements → Architecture → Planning → Agent
  Execution → Sandbox Build → Quality Validation → Recovery → Deployment.
- **Existing project:** GitHub Import → Repository Understanding →
  Architecture Reconstruction → Project Visualization → Improvement
  Planning → Approved Code Changes → Testing → Recovery → Pull Request.

## Non-negotiable principles

- **Security boundaries before capabilities.** Agents receive filesystem,
  network or execution permissions only inside the Assembly Sandbox, with
  explicit tool permissions and human approval where configured.
- **Credentials are never stored in plaintext** and are not exposed to
  agents unless a task strictly requires it.
- **Evidence over assertion.** A feature is complete when Quality Guardian
  evidence says so, not when code exists.
- **Provider independence.** Model providers sit behind adapters; Boom
  Engine must not depend on any single provider.
- **Preserve working code.** Existing components are hardened and extended,
  not rewritten for preference.

## Phase plan

| Phase | Name | Status |
|---|---|---|
| 0 | Repository Audit | ✅ Completed |
| 1 | Platform Foundation, Security Hardening and initial Boom integration | ✅ Completed (deferred items listed below) |
| 2 | BuildSphere Intelligence | ✅ Completed |
| 3 | Boom Engine Hardening and Orchestration | Planned |
| 4 | Agent Runtime | Planned |
| 5 | Project Intelligence | Planned |
| 6 | Assembly Sandbox | Planned |
| 7 | Quality Guardian | Planned |
| 8 | Recovery Engine | Planned |
| 9 | Delivery Platform | Planned |
| 10 | User Experience Platform | Planned |
| 11 | End-to-End Integration | Planned |
| 12 | Production Hardening and BuildSphere Bench | Planned |

> **Historical branch names.** The branches `phase-1-platform-foundation`,
> `phase-1-boom-integration` and `phase-2-boom-engine` come from the
> *earlier* development sequence. `phase-2-boom-engine` contains Boom Engine
> work and is **not** this roadmap's Phase 2 (BuildSphere Intelligence). All
> of them are integrated into `main` and preserved for history; development
> now happens on `main` only (ADR-002).

### Phase 1 — Platform Foundation, Security Hardening and initial Boom integration ✅

Delivered and integrated into `main` (details and evidence:
[`../phases/PHASE_1_PLATFORM_FOUNDATION.md`](../phases/PHASE_1_PLATFORM_FOUNDATION.md)):
platform data model and API, admin-role enforcement, fail-closed identity
stub, path containment, LLM error-leakage fix, enum and migration fixes for
PostgreSQL, Boom reliability fixes (crash-recovery bound, leases, SSE
resume, per-run output), CI with PostgreSQL 16, docker-compose.

**Deferred** (required before real users, Project Intelligence and Delivery):

1. **Real authentication** replacing the `X-User-Id` stub (decision needed:
   OAuth/OIDC provider vs. first-party sessions/JWT).
2. Member invitation and role management endpoints.
3. **Credentials vault** (KMS/Vault-backed encryption, credential service
   and API) and the fix for the nullable-unique constraint on
   `platform_credentials`.
4. Request-size limits and rate limiting on the original AI and platform
   endpoints (Intelligence already has a per-project generation budget).
5. Restrict or remove the untyped `POST /platform/projects/{id}/jobs`.

### Phase 2 — BuildSphere Intelligence ✅

Delivered (details and evidence:
[`../phases/PHASE_2_BUILDSPHERE_INTELLIGENCE.md`](../phases/PHASE_2_BUILDSPHERE_INTELLIGENCE.md)):
provider-independent LLM layer on `google-genai`; idea intake, requirement
extraction with verified provenance, ambiguity detection and clarification,
versioned SRS, feasibility, technology recommendations, architecture
specification; the versioned `ProjectSpecification` contract with readiness
validation and Boom intake; `/v1` Intelligence API.

Not in scope and still open: a UI (no frontend exists), evaluation
datasets for output quality, prompt versioning, additional provider
adapters, running Intelligence steps as Boom stages (Phase 3).

### Phase 3 — Boom Engine Hardening and Orchestration

Evolve the existing linear four-stage pipeline into DAG-based execution
plans with approvals, pause/resume, budgets, agent assignment and
observability (metrics, tracing, correlation IDs). Keep the existing state
machine, database queue, event log and stage-registry pattern; revisit the
`Job`/`BoomRun` overlap.

### Phase 4 — Agent Runtime

Provider-independent agents with roles, tool permissions, context and
memory management, cost limits, streaming and human approvals.
**Constraint:** until the Assembly Sandbox (Phase 6) exists, agents may
only propose changes or operate on non-executing, contained workspaces —
no shell, network or arbitrary filesystem access.

### Phases 5–12

- **5 Project Intelligence** — needs GitHub credentials from the vault
  (Phase 1) and the Agent Runtime.
- **6 Assembly Sandbox** — container-isolated workspaces with resource
  limits; replaces Boom's stubbed validate stage and lifts the Phase 4
  constraint.
- **7 Quality Guardian** — real build/lint/type/test/security gates
  (replacing the self-healer's existence-check "build").
- **8 Recovery Engine** — replaces the self-healer prototype; bounded
  feedback loop with Quality Guardian.
- **9 Delivery Platform** — builds on the credentials vault.
- **10 User Experience Platform**, **11 End-to-End Integration**,
  **12 Production Hardening and BuildSphere Bench**.

## How existing code maps to the systems

| System | Existing code | State |
|---|---|---|
| BuildSphere Intelligence | `src/intelligence/`, `src/llm/` (plus the original `src/intent_parser/`, `src/figma_classifier/`, `src/advisor/`) | Implemented (Phase 2); Gemini adapter only |
| Project Intelligence | — | Not implemented |
| Boom Engine | `src/boom/`, `src/boom/specification_intake.py` | Linear pipeline hardened in Phase 1; accepts Intelligence specifications via the contract; validate stage is a stub; planning from specifications is Phase 3 |
| Agent Runtime | — | Not implemented |
| Assembly Sandbox | `src/code_generator/` (templates only) | Not implemented |
| Quality Guardian | `src/self_healer/build_runner.py` (existence checks) | Not implemented |
| Recovery Engine | `src/self_healer/` (5 hard-coded patterns) | Prototype only |
| Delivery Platform | `platform_credentials` table (schema only) | Not implemented |

## Development workflow

- All work happens directly on `main` (ADR-002); no feature branches or
  pull requests.
- One Conventional Commit per coherent deliverable
  (`feat|fix|test|refactor|docs|chore|ci(scope): ...`), each with tests.
- Run the full suite and quality gates locally before every push
  (`CONTRIBUTING.md`); CI repeats them on PostgreSQL 16 and SQLite.
- No force-pushes, history rewrites or squashing of existing history.
