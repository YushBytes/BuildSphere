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
| 3 | Boom Engine Hardening and Orchestration | ✅ Completed (deferred items below) |
| 4 | Agent Runtime | ✅ Completed (deferred items below) |
| 5 | Project Intelligence | ✅ Completed (deferred items below) |
| 6 | Assembly Sandbox | ✅ Completed (deferred items below) |
| 7 | Quality Guardian | ✅ Completed (deferred items below) |
| 8 | Recovery Engine | ✅ Completed (deferred items below) |
| 9 | Delivery Platform | ✅ Completed (deferred items below) |
| 10 | User Experience Platform | ✅ Completed (deferred items below) |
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
4. Rate limiting per client. (Request-size limits now apply to every
   route and LLM spend is bounded by the usage ledger; both Phase 3.)
5. ~~Restrict or remove the untyped `POST /platform/projects/{id}/jobs`~~:
   job creation returns `410` since Phase 3 (ADR-010).

Items 1–4 remain open; current list: [`PHASE_STATUS.md`](PHASE_STATUS.md).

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
adapters. (Running Intelligence steps through Boom was delivered in
Phase 3.)

### Phase 3 — Boom Engine Hardening and Orchestration ✅

Delivered (details and evidence:
[`../phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md`](../phases/PHASE_3_BOOM_ENGINE_ORCHESTRATION.md)):
a generic durable task engine (dependency graphs, task leases with fencing,
bounded retries with backoff and jitter, deadlines, cooperative
cancellation, resume, ordered resumable events); the asynchronous
Engineering Brief workflow with hashed specification snapshots and
version-bound human approval; deterministic planning from approved
snapshots; the LLM usage ledger with configurable budgets; the artifact
registry; the provider-neutral identity boundary; the sandbox job
contract (contract only); retirement of the legacy LaunchPad pipeline.
ADR-007 to ADR-012.

**Deferred:** managed authentication (vendor not chosen), usage
reservation reconciliation, role restrictions on run cancel/resume.

### Phase 4 — Agent Runtime ✅

Delivered (details and evidence:
[`../phases/PHASE_4_AGENT_RUNTIME.md`](../phases/PHASE_4_AGENT_RUNTIME.md)):
versioned agent and tool registries; task-scoped immutable context; tool
permissions enforced in code by one central policy; human approval bound
to the exact operation and input, implemented as Boom task suspension;
bounded (steps, time, tokens) and metered execution inside Boom tasks;
three built-in agents (Requirements Analyst, Architecture Analyst,
Engineering Planner); a deterministic fake provider and a Docker Compose
integration test in CI. ADR-013.

**Constraint kept until Phase 6:** agents only analyzed and proposed — no
shell, network, credential or project-file access. Phase 6 added mediated
workspace and sandbox tools; direct host access is still never granted. **Deferred:** persistent project memory, an approval-expiry
sweeper, streaming.

### Phase 5 — Project Intelligence ✅

Delivered (details and evidence:
[`../phases/PHASE_5_PROJECT_INTELLIGENCE.md`](../phases/PHASE_5_PROJECT_INTELLIGENCE.md)):
public GitHub import (exact commit, strict host/redirect allowlist) and
safe archive upload into immutable, content-addressed snapshots; file
inventory and language detection; static analysis without executing
anything (Python AST; JS/TS and SQL heuristic); dependency, API and
database extraction; evidence-backed architecture reconstruction; static
risk indicators; the Project X-Ray knowledge graph with search and
traversal APIs; generated documentation; all through Boom; a read-only,
evidence-checked repository analyst agent. ADR-014.

**Deferred:** private repositories (need the credentials vault and
verified authentication), deep analysis beyond Python, vulnerability
verdicts and coverage (Quality Guardian), the visual X-Ray client
(Phase 10).

### Phase 6 — Assembly Sandbox ✅

Delivered (details and evidence:
[`../phases/PHASE_6_ASSEMBLY_SANDBOX.md`](../phases/PHASE_6_ASSEMBLY_SANDBOX.md)):
workspaces copied from immutable snapshots with revision hashes; sandbox
job contract 1.1; a Docker backend with a `hardened` gVisor profile
(required in production) and a `standard` runc profile for development,
both with no network, read-only root, dropped capabilities, a non-root
user and runtime-enforced CPU, memory, pids, disk and time limits; a
deterministic fake backend; execution only inside Boom tasks, approved per
exact operation (spec hash) and fenced; safe result collection into the
artifact registry; cleanup and orphan reconciliation; tenant-scoped API;
mediated agent tools. ADR-015.

**Deferred:** network allowlists (egress proxy), previews, dependency
caches, other runners (Kubernetes, Firecracker), user-supplied images,
a deployed sandbox worker host, external security assessment.

### Phase 7 — Quality Guardian ✅

Delivered (details and evidence:
[`../phases/PHASE_7_QUALITY_GUARDIAN.md`](../phases/PHASE_7_QUALITY_GUARDIAN.md)):
quality runs bound to a frozen snapshot or workspace revision; versioned
profiles (quick, standard, comprehensive) with project overrides;
execution checks (Python build, pytest/unittest, ruff lint and format,
mypy, Alembic upgrade/downgrade on a disposable database) as Assembly
Sandbox jobs approved per plan hash, through versioned harnesses; static
checks (secrets with redaction, SAST indicators, dependency
vulnerabilities from an offline OSV bundle, API contract, migration
graph, architecture policy, accessibility, performance signals);
evidence and finding lifecycle with audited waivers; a deterministic gate
in which missing evidence never passes; JSON/Markdown reports; run
comparison; a read-only Quality Analyst agent. ADR-016.

**Deferred:** execution checks for JavaScript/TypeScript, Java, Go, Rust
and .NET (toolchain images, dependency caches); network-backed advisory
feeds; runtime API tests; non-SQLite disposable databases; browser
accessibility scans; benchmarks; YAML OpenAPI validation; CI/PR
integration; automatic repair (Phase 8).

### Phase 8 — Recovery Engine ✅

Delivered (details and evidence:
[`../phases/PHASE_8_RECOVERY_ENGINE.md`](../phases/PHASE_8_RECOVERY_ENGINE.md)):
recovery cases with an explicit, audited, compare-and-set state machine;
immutable baselines rebuilt from Quality Guardian's verified input
manifest; deterministic failure classification; diagnosis separating
verified observations from AI hypotheses (Root-Cause Analyst); structured,
hash-bound patches from deterministic generators or the Repair Planner,
validated for paths, scope, staleness and limits; deterministic risk
(PROHIBITED never approvable, HIGH acknowledged); exact owner/admin
approval of the proposal hash; patch application by a BuildSphere harness
in the Assembly Sandbox producing a new revision; Quality Guardian
verification with delegated, exactly-bound plan approval; line-mapped
regression comparison; rollback preserving history. ADR-017.

**Deferred:** promoting verified repairs into user workspaces, branches or
commits (Phase 9); repairs for dependency, secret and environment
categories; sandboxed formatter-generated fixes; binary changes;
multi-attempt autonomous loops; external security assessment.

### Phase 9 — Delivery Platform ✅

Delivered (details and evidence:
[`../phases/PHASE_9_DELIVERY_PLATFORM.md`](../phases/PHASE_9_DELIVERY_PLATFORM.md)):
delivery cases with a 22-state, audited, compare-and-set state machine,
bound to a Quality Guardian run (exact revision, latest gate decision,
verified input manifest) and optionally a VERIFIED recovery case;
deterministic eligibility in which FAIL/BLOCKED/INCOMPLETE gates block
delivery unless an owner/admin records an audited waiver under a policy
that allows it; hash-bound change sets with reviewable diffs, conflict,
stale-target, path, symlink, binary, secret and deletion checks; approved
commits on dedicated branches, verified object by object, fast-forward
only, never forced; a provider-neutral repository interface with a GitHub
adapter (REST git data API) and deterministic fake providers; releases
with deterministic identities and policy-driven versions; Python
source-archive builds in the Assembly Sandbox with re-verified artifacts
and provenance; environments (development, staging, production) and
deployments through a provider-neutral interface (fake provider only),
production requiring an approved release and an explicit plan approval;
a fail-closed credential/secret boundary (no vault selected; development
references separated); SSRF-guarded health verification (INCOMPLETE when
no check is available); verified, authorized rollback with reported
limitations; versioned delivery policies; three Boom workflows; a
read-only Release Analyst agent; chained JSON/Markdown reports. ADR-018.

**Deferred:** a production vault or credential provider and a GitHub App
(live repository writes and private repositories are unavailable in
production until then); live deployment providers; pull-request creation;
wheels and non-Python builds; signed provenance; binary transfer;
environment promotion workflows; repository-side rollback.

### Phase 10 — User Experience Platform ✅

Delivered (details and evidence:
[`../phases/PHASE_10_USER_EXPERIENCE_PLATFORM.md`](../phases/PHASE_10_USER_EXPERIENCE_PLATFORM.md)):
the BuildSphere web application (`web/`, Next.js 16, TypeScript strict,
Tailwind 4): an application shell and design system; a dashboard built
from real data; projects; the Intelligence workflow with hash-bound brief
approval; Project Intelligence; an evidence-backed Project X-Ray graph
with an accessible table view; Boom workflow monitoring with live SSE
events; agent, sandbox, quality, recovery, delivery, release and
deployment interfaces with exact-hash approvals behind confirmation; an
Approval Center; activity and settings. The API key stays on the server
behind an allow-listed proxy; a provider-neutral identity adapter labels
the development identity and refuses it in production builds unless
explicitly overridden. One backend addition: `GET /platform/organizations`.

**Deferred:** an authentication provider; notifications and member
management (no backend); policy editors; trend charts (no time series);
live deployment providers and a secret vault (Phase 9 limits).

### Phase 11 — End-to-End Integration ✅

Delivered (details and evidence:
[`../phases/PHASE_11_END_TO_END_INTEGRATION.md`](../phases/PHASE_11_END_TO_END_INTEGRATION.md)):
an integration audit from source (ten findings, all resolved); a canonical
30-step lifecycle test from idea to deployment through the public API;
an OpenAPI-driven multi-tenant isolation matrix over every project-scoped
route; cross-system integrity and failure tests (all 20 failure scenarios
mapped); workflow ownership so the generic run controls cannot bypass a
domain system; a read-only project-level agent approvals list; a fix that
records deployment integrity failures; frontend fixes (agent status,
engineering plan, ownership, invalid identity, an identity-switch race);
a client-bundle secret scan; and a live browser e2e against the compose
stack. New CI `integration` job.

**Deferred:** production authentication, secrets vault and live providers
(unchanged limits); role restriction of generic run controls.

### Phase 12 — Production Hardening and BuildSphere Bench ✅

Delivered (details and evidence:
[`../phases/PHASE_12_PRODUCTION_HARDENING_AND_BENCH.md`](../phases/PHASE_12_PRODUCTION_HARDENING_AND_BENCH.md)):

- a production readiness audit;
- a provider-neutral OIDC relying party with server-side sessions; production refuses the development identity;
- least-privilege cancel and resume;
- a secret-store contract with a Vault KV v2 adapter and managed secrets;
- a GitHub App repository credential adapter and a deployment-provider contract suite;
- database-backed rate limiting, usage-reservation reconciliation and organization usage;
- production startup validation;
- request ids, JSON logs, bounded metrics and split health;
- backup, restore and verification tooling;
- a measured performance smoke;
- an in-product readiness evaluation;
- **BuildSphere Bench**: versioned datasets, evaluators over the real components, pinned runs in Boom, immutable
  results, reports, compatible comparisons, regression detection, API and UI.

**External blockers (not fabricated):** a real identity provider, secret store, GitHub App and deployment platform;
production infrastructure and an external security assessment. Configured-mode (AI-quality) Bench runs need live LLM
calls.

## How existing code maps to the systems

| System | Existing code | State |
|---|---|---|
| BuildSphere Intelligence | `src/intelligence/`, `src/llm/` | Implemented (Phases 2–3); runs through Boom; Gemini adapter plus a deterministic fake provider for tests |
| Project Intelligence | `src/project_intel/`, `src/workflows/project_intel*.py` | Implemented (Phase 5); private repositories deferred |
| Boom Engine | `src/boom/engine/`, `src/boom/planning.py`, `src/boom/specification_intake.py`, `src/workflows/` | Implemented (Phase 3): generic durable task orchestration, approvals, deterministic planning |
| Agent Runtime | `src/agents/`, `src/workflows/agents*.py`, `src/workflows/agent_tools.py` | Implemented (Phase 4) |
| Assembly Sandbox | `src/sandbox/`, `src/workflows/sandbox*.py`, `src/boom/sandbox_contract.py` | Implemented (Phase 6); network allowlists and previews deferred |
| Quality Guardian | `src/quality/`, `src/workflows/quality*.py`, `docker/quality-tools/` | Implemented (Phase 7); execution checks for Python only |
| Recovery Engine | `src/recovery/`, `src/workflows/recovery*.py` | Implemented (Phase 8); every repair needs a human approval |
| Delivery Platform | `src/delivery/`, `src/workflows/delivery*.py` | Implemented (Phase 9); fake deployment provider only; live writes need a credential provider |

## Development workflow

- All work happens directly on `main` (ADR-002); no feature branches or
  pull requests.
- One Conventional Commit per coherent deliverable
  (`feat|fix|test|refactor|docs|chore|ci(scope): ...`), each with tests.
- Run the full suite and quality gates locally before every push
  (`CONTRIBUTING.md`); CI repeats them on PostgreSQL 16 and SQLite.
- No force-pushes, history rewrites or squashing of existing history.
