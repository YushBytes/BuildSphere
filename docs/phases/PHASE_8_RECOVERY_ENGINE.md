# Phase 8: Recovery Engine (completed, with deferred items)

**Goal:** a controlled engineering recovery system, not an unrestricted coding agent: real evidence to diagnose problems, minimal patches to correct them, exact human approval to authorize changes, the hardened Assembly Sandbox to apply them, and Quality Guardian to independently verify every result.

Decision: [ADR-017](../decisions/ADR-017-recovery-engine.md). Design: [`recovery-engine.md`](../architecture/recovery-engine.md). API: [`recovery-engine-api.md`](../api/recovery-engine-api.md). Security: [`RECOVERY_ENGINE_SECURITY.md`](../security/RECOVERY_ENGINE_SECURITY.md).

## Starting point (verified)

`main` and `origin/main` at `f2ec405` (Phase 7), CI green. Reused, not duplicated: Boom (workflows, suspension, run-finished hooks, fencing, retries, cancellation, events), the Agent Runtime (registry, central permissions, metered client, usage ledger and budgets, evidence-checked outputs), Project Intelligence (blob store, inventory, import graph), the Assembly Sandbox (`create_execution`, workspaces, approvals bound to spec hashes, cleanup), Quality Guardian (runs, checks, findings, gate, reports), the artifact registry, the audit log and the identity boundary.

## Delivered

| Area | Deliverable |
|---|---|
| Cases and state | 15-state machine with explicit transitions; compare-and-set updates; recorded, emitted and audited history; `VERIFIED` guarded by an actual verification result |
| Baseline | Immutable base workspace rebuilt from Quality Guardian's verified input manifest (new `init` artifact) or the snapshot, revision-hash verified |
| Classification | Deterministic, 17 categories, environment vs source defects |
| Context | Scoped, redacted context and change scope (affected files, imports, importers, nearby tests); test failures located via test ids |
| Diagnosis | Observations / hypotheses / inferences / unknowns; repairability and recommended action; Root-Cause Analyst agent when needed |
| Proposals and patches | Structured hash-bound patches (`buildsphere.patch/1`); deterministic generator (ruff F401) or Repair Planner agent; validation of paths, scope, staleness, overlaps, binary, limits; unified diffs |
| Risk | LOW / MEDIUM / HIGH / PROHIBITED, deterministic, with reasons |
| Approval | Owner/admin, exact proposal hash (files, hashes, patch, risk, application and verification plans), HIGH acknowledgement, invalidation on new proposals or cancellation |
| Application | BuildSphere patch harness in the Assembly Sandbox (patch inside the job spec); every output hash and the predicted revision re-verified; new revision in a repair workspace |
| Verification | Quality Guardian run on exactly the repaired revision with delegated, exactly bound plan approval |
| Regression detection | Line-mapped comparison, test-id matching, resolved only when re-run conclusively, check regressions, limitations; five outcomes |
| Rollback | Admin or policy-automatic; hash-verified restore; history preserved |
| Policies | Versioned project policies (limits, budgets, allowed risks, profile, rollback); no auto-approval |
| Boom | `recovery_analysis@1`, `recovery_proposal@1`, `recovery_repair@1`; child agent/sandbox/quality runs waited on without holding workers; reconcile |
| Agents | `root_cause_analyst@1`, `repair_planner@1`; read-only tools `recovery.get_case@1`, `recovery.read_file@1` (`recovery.read`) |
| API | 22 routes under `/v1/projects/{id}/recovery` |
| Data | Migration `c0d1e2f3a4b5`: 8 tables + 2 nullable `quality_runs` columns |
| Operations | Compose smoke `scripts/compose_recovery_smoke.py`; CI `sandbox-real` runs the recovery real-runtime tests under gVisor |

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Recovery cases work | ✅ | flow tests, compose smoke |
| Durable, valid state transitions | ✅ | `test_state_machine`, `test_concurrent_state_changes_are_compare_and_set`, `test_a_stale_worker_cannot_move_the_case` |
| Classification from real evidence | ✅ | `test_classification_uses_evidence_and_separates_environment`, `test_environment_failures_are_not_answered_with_a_patch` |
| Hypotheses separated from facts | ✅ | `test_diagnosis_keeps_facts_and_hypotheses_apart`, `test_agent_hypothesis_and_plan_are_validated_approved_applied_and_verified` |
| Structured, traceable proposals | ✅ | proposal hash, patch, diffs, plans; flow tests |
| Minimal, validated patches; stale revisions rejected | ✅ | patch unit tests, `test_stale_or_unexpected_agent_edits_are_rejected`, `test_a_changed_baseline_blocks_approval` |
| Risk policy | ✅ | `test_risk_levels`, `test_prohibited_changes`, `test_high_risk_needs_explicit_acknowledgement` |
| Exact, auditable approval | ✅ | `test_approval_is_exact_admin_only_and_invalidated_by_a_new_proposal`, `test_a_tampered_proposal_is_never_applied` |
| Patches applied only in the sandbox; snapshots unchanged | ✅ | end-to-end test (sandbox job, snapshot and base unchanged), guard test, real tests |
| Immutable, hash-verified repaired revisions | ✅ | capture checks; end-to-end expected = repaired revision |
| Independent Quality Guardian verification | ✅ | end-to-end, delegation test |
| Regressions identified | ✅ | `test_regression_fails_verification_and_policy_rollback_restores`, `test_comparison_maps_lines_so_shifted_findings_are_not_new` |
| Missing checks cannot produce VERIFIED | ✅ | `test_missing_evidence_never_yields_verified`, `test_outcomes`, compose smoke |
| Failed repairs reported | ✅ | `test_a_repair_that_leaves_the_defect_fails_verification`, `test_targets_resolved_but_gate_failing_is_only_partial` |
| Safe rollback | ✅ | `test_manual_rollback_restores_the_base_revision_and_preserves_history` |
| Boom owns orchestration | ✅ | three workflows; reconcile and fencing tests |
| Metered agents | ✅ | ledger assertions; compose budget enforcement |
| Multi-tenant security | ✅ | `test_tenant_isolation`, `test_agents_cannot_read_another_projects_case` |
| PostgreSQL and SQLite migrations | ✅ | round trip with `alembic check`, both engines |
| Real gVisor integration | ✅ (CI runner) | CI `sandbox-real`: 2 recovery tests passed under gVisor `release-20261130.0` |

## Test evidence

### Local

| Check | Result |
|---|---|
| Full suite, SQLite | 836 passed, 17 skipped (14 opt-in real-runtime tests; 2 PostgreSQL-integration tests; 1 symlink test that Windows does not permit) |
| Full suite, PostgreSQL 16 (disposable container, incl. PostgreSQL-integration tests) | 841 passed, 15 skipped (14 opt-in real-runtime tests; 1 symlink test that Windows does not permit) |
| Alembic `upgrade head` → `check` → `downgrade b9c0d1e2f3a4` → `downgrade base` → `upgrade head` → `check` | PostgreSQL and SQLite: clean, no drift |
| Real runtime, **standard** profile (runc, Docker Desktop 29.8.0) | Recovery: 2 passed with the digest-pinned tool image: real ruff F401 → deterministic proposal → patch harness in the sandbox → real verification → **VERIFIED**; real syntax-error repair via the (fake-provider) planner. Without the tool image the syntax repair resolves its target but ends INCOMPLETE_VERIFICATION (no ruff evidence), as designed |
| Compose smoke (agents, project intelligence, sandbox, quality, **recovery**) | All five PASS (PostgreSQL + worker, fake LLM + fake runtime, empty env file, budget enforced) |
| ruff baseline, strict, format; mypy (136 files) | Clean |

### GitHub Actions (run 47410430575, commit `d8f7fbd`, all jobs green on the first run)

| Job | Result |
|---|---|
| Tests | PostgreSQL 16: 842 passed, 14 skipped (including the PostgreSQL-integration tests); SQLite: 837 passed, 16 skipped. The symlink-escape test runs on Linux CI |
| Lint, types, dependency audit | ruff baseline and strict pass; 200 files formatted; mypy: no issues in 136 files; pip-audit: no known vulnerabilities |
| Docker image build + compose integration | `PASS` for agent runtime, project intelligence, assembly sandbox, quality guardian and **recovery engine** |
| Real runtime (**hardened** profile) | gVisor `runsc release-20261130.0`: sandbox probes 9 passed, Quality Guardian 3 passed, **Recovery Engine 2 passed**: real ruff F401 finding → deterministic proposal → approval → patch harness in gVisor → hash-verified new revision → real Quality Guardian verification → **VERIFIED**; real syntax-error repair verified the same way |

This is evidence from a CI runner, not an independent security assessment.

## Deferred (not implemented)

- Promoting a verified repair into a user's workspace, a branch or a commit (Phase 9 delivery).
- Repairs for dependency (version upgrades), secret exposure (rotation) and environment failures; these go to human review with a recommended action.
- Formatter-generated fixes run in the sandbox; binary changes.
- Multi-attempt autonomous repair loops (each proposal needs a person; attempts are bounded).
- External security assessment.
