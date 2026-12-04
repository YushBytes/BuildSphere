# Recovery Engine (Phase 8)

Controlled diagnosis and repair. Quality Guardian identifies and verifies problems; the Recovery Engine investigates them, proposes a minimal correction, applies it in the Assembly Sandbox after an exact human approval, and has Quality Guardian verify the result. A repair is successful only when it is authorized, applied safely and independently verified. Decision record: [ADR-017](../decisions/ADR-017-recovery-engine.md). API: [`recovery-engine-api.md`](../api/recovery-engine-api.md). Security: [`RECOVERY_ENGINE_SECURITY.md`](../security/RECOVERY_ENGINE_SECURITY.md).

## Components

| Module | Responsibility |
|---|---|
| `src/recovery/contracts.py` | States and transitions, categories, risk levels, outcomes, requests |
| `src/recovery/policy.py` | Versioned recovery policy (default + project versions) |
| `src/recovery/baseline.py` | Immutable base workspace from the verified input manifest or snapshot |
| `src/recovery/classify.py` | Deterministic failure classification from Quality Guardian evidence |
| `src/recovery/context.py` | Scoped, redacted context and the change scope |
| `src/recovery/diagnosis.py` | Observations vs hypotheses vs inferences vs unknowns; repairability |
| `src/recovery/repairs.py` | Deterministic generators (ruff F401) |
| `src/recovery/patches.py` | Structured patch building, validation, application, diffs, line maps |
| `src/recovery/risk.py` | LOW / MEDIUM / HIGH / PROHIBITED with reasons |
| `src/recovery/proposals.py` | Application and verification plans; proposal hash |
| `src/recovery/harness.py` | In-sandbox patch harness and its command encoding |
| `src/recovery/compare.py` | Line-mapped baseline comparison; verification outcome |
| `src/recovery/report.py` | JSON / Markdown recovery reports |
| `src/recovery/models.py` | 8 tables (migration `c0d1e2f3a4b5`) |
| `src/workflows/recovery.py` | Boom workflows, handlers, state transitions, rollback, cancellation, wake-ups |
| `src/workflows/recovery_api.py`, `recovery_tools.py` | API; read-only agent tools |

## State machine

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> ANALYZING
  ANALYZING --> DIAGNOSED
  ANALYZING --> NEEDS_HUMAN_REVIEW
  DIAGNOSED --> PROPOSAL_READY
  DIAGNOSED --> NEEDS_HUMAN_REVIEW
  DIAGNOSED --> REJECTED: prohibited proposal
  PROPOSAL_READY --> AWAITING_APPROVAL
  AWAITING_APPROVAL --> APPROVED: owner/admin, exact hash
  AWAITING_APPROVAL --> REJECTED
  APPROVED --> APPLYING
  APPLYING --> APPLIED: sandbox, hashes verified
  APPLYING --> FAILED
  APPLIED --> VERIFYING: Quality Guardian run
  VERIFYING --> VERIFIED: outcome VERIFIED only
  VERIFYING --> FAILED: FAILED_VERIFICATION
  VERIFYING --> NEEDS_HUMAN_REVIEW: partial / incomplete
  FAILED --> ROLLED_BACK
  VERIFIED --> ROLLED_BACK
  NEEDS_HUMAN_REVIEW --> ROLLED_BACK
  FAILED --> ANALYZING: new proposal
  REJECTED --> ANALYZING
  ROLLED_BACK --> ANALYZING
  NEEDS_HUMAN_REVIEW --> ANALYZING
```

Every non-terminal state can also move to `CANCELLED` (see `contracts.TRANSITIONS` for the exact table). Transitions are compare-and-set; stale workers and concurrent API calls cannot overwrite a newer state (`StaleState`), and every change is recorded (`/cases/{id}/events`) and audited.

## Workflows (Boom)

| Workflow | Tasks |
|---|---|
| `recovery_analysis@1` | `init` (verify baseline) → `context` → `classify` → `diagnose` (Root-Cause Analyst child run if needed) → `propose` (deterministic generator or Repair Planner child run) → `validate` (patch, scope, limits, risk, proposal hash) → `report` |
| `recovery_proposal@1` | `propose` → `validate` → `report` (a new proposal revision; earlier approvals are invalidated) |
| `recovery_repair@1` | `authorize` → `prepare` (repair workspace) → `apply` (sandbox job) → `capture` (verify hashes, new revision) → `verify` (Quality Guardian run, delegated approval) → `compare` → `outcome` → `rollback` (policy) → `report` → `cleanup` |

Steps that wait on a child run suspend (no worker held) and are woken after the child's commit by the run-finished hook; `POST /recovery/reconcile` resumes anything a crash missed. Steps observe halted states (`FAILED`, `REJECTED`, `CANCELLED`, ...) and stop, so reports and cleanup still run.

## Classification

Categories: `SYNTAX_ERROR`, `TEST_FAILURE`, `TEST_COLLECTION_ERROR`, `BUILD_FAILURE`, `TYPE_ERROR`, `LINT_ERROR`, `FORMATTING_ERROR`, `DEPENDENCY_ISSUE`, `SECURITY_FINDING`, `SECRET_EXPOSURE`, `API_CONTRACT_VIOLATION`, `MIGRATION_FAILURE`, `ARCHITECTURE_VIOLATION`, `RESOURCE_LIMIT`, `SANDBOX_FAILURE`, `ENVIRONMENT_FAILURE`, `UNKNOWN`. Findings map by check and rule; check-level failures map by status and reason code (e.g. `DEPENDENCIES_UNAVAILABLE`, `TOOL_UNAVAILABLE` → `ENVIRONMENT_FAILURE`; `blocked` → `SANDBOX_FAILURE`; `timed_out` → `RESOURCE_LIMIT`). Environment, sandbox, resource, secret and dependency categories go to human review with a recommended action (fix the environment, restore the sandbox, revoke and rotate the secret, upgrade the dependency deliberately). A manual case's reported category is recorded as unverified.

## Diagnosis model

`observations` (verified, with finding/check/evidence ids) · `probable_root_cause` (basis `tool_result` | `hypothesis` | `unknown`, confidence) · `hypotheses` (AI, labelled, with cited evidence) · `inferences` · `unknowns` · `environmental_factors` · `repairability` (`repairable` | `not_source_repairable` | `unsupported_category` | `insufficient_evidence`) · `recommended_action`. Test failures are located through their test id (JUnit classname → test module).

## Proposal and patch format

```json
{"schema": "buildsphere.patch/1", "base_revision_sha256": "…",
 "files": [{"path": "app/core.py", "op": "modify", "base_sha256": "…", "new_sha256": "…", "new_size": 82,
            "hunks": [{"start_line": 1, "old_lines": ["import os"], "new_lines": []}],
            "reason": "Remove the unused import `os` reported by ruff F401"}]}
```

A proposal adds the predicted repaired revision, risk and reasons, explanation (summary, expected outcome, side effects; AI-generated where applicable), the application plan (harness label and template hash, image, limits, `network: none`, exact command hash), the verification plan (profile, harness hashes, expected revision, targets, outcome rules, failure handling), staleness conditions and the proposal hash. Reviewers see unified diffs (`GET /proposals/{id}`, `/files`).

## Change scope and limits

A proposal may only touch the case's change scope: files referenced by target findings (or given in a manual case), their internal imports and importers, and nearby tests (max 30 files). Policy limits: files changed (5), changed lines (200), patch bytes (64 KiB), proposals per case (3), LLM tokens per case (300 000; 0 disables AI), patch-application wall clock (600 s).

## Verification and regression detection

The verification run uses the baseline run's profile (policy may name another). Comparison:
- maps each baseline finding's line through the approved patch (edited regions map to the new region), matches tests by id and untouched files by fingerprint;
- reports resolved (only if the check re-ran conclusively), remaining, not re-verified, new, severity changes, check regressions and incomplete checks, with limitations (different profiles or rule versions make runs incomparable).

| Outcome | When |
|---|---|
| VERIFIED | completed run on the exact repaired revision, all targets resolved, no new blocking finding or check regression, gate PASS |
| PARTIALLY_VERIFIED | some targets remain, or targets resolved but the gate fails for other reasons |
| FAILED_VERIFICATION | no target resolved, or a new blocking finding / check regression |
| INCOMPLETE_VERIFICATION | run not completed, wrong revision, incomparable runs, a target's check without conclusive evidence, gate INCOMPLETE/BLOCKED |
| NEEDS_HUMAN_REVIEW | no target to confirm (manual cases) |

## Rollback

`POST /cases/{id}/rollback` (owner/admin, reason) or policy `automatic_on_failed_verification` restores every changed file of the repair workspace from the content store and checks that the revision hash equals the base revision. History is preserved.

## Limitations

- Deterministic repairs exist only for ruff F401; everything else needs the Repair Planner (an LLM) and a person's approval.
- A verified repair lives in a repair workspace; promoting it into a user's workspace, a branch or a commit is Phase 9.
- Text files only; formatting fixes are not generated by running a formatter.
- Verification inherits Quality Guardian's coverage: without the curated tool image most Python checks are not supported, so cases end INCOMPLETE rather than VERIFIED.
