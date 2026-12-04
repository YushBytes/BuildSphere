# ADR-016: Quality Guardian: evidence-driven verification on Boom and the Assembly Sandbox

- **Status:** Accepted (2026-12-04).
- **Context:** Phase 7 must decide whether a project or change meets engineering requirements using execution evidence and deterministic analysis. Constraints:
  - an AI agent's claim of success is never evidence;
  - project code runs only in the Assembly Sandbox (ADR-015): no network, curated digest-pinned images, gVisor in production;
  - Boom owns orchestration (ADR-007); the artifact registry, identity boundary (ADR-012) and Agent Runtime (ADR-013) are reused;
  - most checks cannot run for most ecosystems today (no dependency installation without network, few curated toolchains).

## Decision

- **A quality run verifies one frozen input.**
  - At creation the requested snapshot, or workspace at the requested `workspace_revision`, is copied into a private *verification workspace*. Later edits never reach a running verification; a stale revision is refused (`WORKSPACE_REVISION_MISMATCH`).
  - `init` re-verifies the revision hash and every blob (`INPUT_INTEGRITY_FAILED` blocks the run).
  - The run records input identity (snapshot, manifest hash, revision, commit), the resolved profile, guardian/rule versions, image digests, harness hashes and the Boom run.
- **Profiles are versioned data.** `quick@1`, `standard@1`, `comprehensive@1` list checks, which are *required*, gate rules (category × minimum severity × minimum confidence × finding kinds), the accept-risk limit and sandbox limits. A project may store an admin-approved, versioned override; the fully resolved profile is recorded on each run and is the only input the gate reads.
- **Check status says what was verified.** `passed`/`failed` (a tool verdict), `completed` (analysis ran; verdict via findings), `not_applicable`, `not_supported`, `incomplete`, `error`, `timed_out`, `blocked`, `cancelled`. Only `passed`, `failed`, `completed` are conclusive.
- **Gate precedence: FAIL > BLOCKED > INCOMPLETE > NOT_APPLICABLE > PASS.** A missing or unsupported required check can never produce PASS; a failed check is never hidden by the secondary score.
- **Execution goes through Assembly Sandbox jobs, approved per plan.**
  - The planner turns applicable execution checks into exact sandbox requests (image name, argv, limits, declared outputs, `network: none`). Their canonical hash is `plan_sha256`.
  - The `approval` gate waits for an owner/admin to approve that hash. Child jobs are created through `create_execution` with `approval_source = quality_plan:<run>`, which binds each job to its own spec hash; the family task re-checks `plan_hash(plan) == plan_sha256 == approved` before submitting (`PLAN_APPROVAL_MISMATCH` otherwise).
  - **Harnesses** are small BuildSphere-owned Python programs (build, pytest, unittest, ruff, ruff format, mypy, Alembic) shipped inside the command as compressed base64 chunks behind a fixed loader (job arguments are limited to 1000 characters). The approved hash therefore covers the harness bytes; plan views show each harness's source and sha256. Harnesses never install anything and report `tool_unavailable` when a tool is missing.
- **Families wait without holding a worker.** Execution family tasks submit jobs, then raise `TaskSuspended`. A new, narrow Boom extension, `Registry.add_run_finished_hook`, lets Quality Guardian register an `after_commit` callback when a `sandbox_execution` run finishes; the callback calls `release_suspended` for the waiting family. Hooks cannot write or raise inside the engine transaction. `POST /quality/reconcile` (and the suspension's own `still_waiting` check) recover anything a crash missed.
- **Static checks analyze the frozen input in the task, never executing it.** Secrets, SAST, dependency vulnerabilities, API contract, migration graph, architecture policy, accessibility and performance signals reuse the Phase 5 analyzers and inventory.
- **Vulnerability intelligence is an offline OSV-format bundle** (`QUALITY_ADVISORY_DB`, schema `buildsphere.advisory-bundle/1`) with recorded source, version, generation time and sha256. Nothing is fetched at scan time. Results are three-valued (vulnerable / no known vulnerabilities / unknown). No bundle means `SCAN_INCOMPLETE`.
- **Findings have stable fingerprints** (never derived from secret values) and a per-project lifecycle (`quality_finding_states`): `new`, `existing`, `suppressed`, `accepted_risk`. Resolution is claimed only by comparison when the later run executed the producing check conclusively with the same rule set. Suppression/accepted risk needs an owner/admin, a reason (≥ 10 characters) and is audited; critical findings cannot be accepted as risk; agents have no route or tool for it. Re-evaluation records a new gate decision and new reports.
- **The Quality Analyst agent is read-only.** It reads results through two read-only tools (`quality.read` permission), must cite finding or check ids from tool results, and must echo the deterministic gate outcome exactly (output checks reject anything else).
- **Persistence:** migration `b9c0d1e2f3a4`, eight additive tables. Reports (JSON + Markdown) and per-check analysis outputs are artifacts.
- **Compatible contract widening:** the digest-pinned image reference now also accepts a `host:port/` registry prefix (e.g. a private registry). Every existing reference still validates; contract version stays 1.1.

## Consequences

- Verification evidence is reproducible and traceable: input revision, plan hash, job spec hashes, image digests, harness hashes, artifact hashes.
- Coverage is honest and, today, narrow: execution checks are implemented for Python only; other ecosystems are detected and reported as not supported. Projects without lockfiles get `incomplete` dependency scans.
- Every quality run that executes code needs one human approval (a fresh verification workspace always has the sandbox's `initial_execution` reason).
- **Deferred:** other ecosystems' toolchain images and dependency caches; network-backed advisory feeds; runtime API tests; PostgreSQL (non-SQLite) disposable databases inside the sandbox; browser-based accessibility scans; benchmarks; YAML OpenAPI validation; CI/PR integration (Phase 9); any automatic repair (Phase 8).
