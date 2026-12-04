# Recovery Engine security (Phase 8)

**Scope:** diagnosing and repairing untrusted project code. Design: [recovery-engine.md](../architecture/recovery-engine.md), [ADR-017](../decisions/ADR-017-recovery-engine.md). Execution isolation is the Assembly Sandbox's ([ASSEMBLY_SANDBOX_SECURITY.md](ASSEMBLY_SANDBOX_SECURITY.md)); verification is Quality Guardian's ([QUALITY_GUARDIAN_SECURITY.md](QUALITY_GUARDIAN_SECURITY.md)).

> **Honest status.** The Recovery Engine is not an autonomous production repair system. Every repair needs a human owner/admin approval of an exact proposal; HIGH-risk repairs need an explicit acknowledgement; PROHIBITED repairs are refused. Real-runtime evidence: both recovery real-runtime tests passed under gVisor `release-20261130.0` in CI run 47410430575 (see [PHASE_8](../phases/PHASE_8_RECOVERY_ENGINE.md#test-evidence)); that is a CI runner, not a production host. No external assessment has been done.

## Controls

| Requirement | Control | Evidence |
|---|---|---|
| Execution only in the sandbox; gVisor in production | Patch application is an Assembly Sandbox job (`create_execution`) running BuildSphere's patch harness; verification is a Quality Guardian run (sandbox jobs). Recovery modules import no process/network modules and call no `eval`/`exec`. Production refuses non-hardened sandboxes (inherited) | `test_recovery_never_executes_or_reaches_the_network`; real tests assert backend, runtime profile, `network: none` |
| No network, host env or host secrets | Inherited sandbox controls; the application job has no environment variables and `network: none` | real tests; job spec assertions |
| Snapshot and baseline immutability | Base workspace rebuilt from the verified manifest; repairs write a separate repair workspace; the base revision hash is re-verified at every step | `test_deterministic_repair_is_applied_in_the_sandbox_and_verified` (snapshot and base unchanged), `test_a_changed_baseline_blocks_approval` |
| Proposal hash verification; exact approval | Proposal hash covers files, hashes, patch, risk, application and verification plans; recomputed at approval and at `authorize`; approvals invalidated by newer proposals or cancellation | `test_approval_is_exact_admin_only_and_invalidated_by_a_new_proposal`, `test_a_tampered_proposal_is_never_applied` |
| Path safety | Canonical relative paths only; traversal, absolute, Windows-drive, backslash, `.git`, credential files refused; files outside the change scope refused; the harness refuses symlinks (any component), hard links, non-regular files and escapes | `test_unsafe_paths_are_rejected`, `test_out_of_scope_edits_are_rejected`, `test_harness_refuses_symlink_and_hardlink_escapes` |
| Stale patches | Base hashes checked when building, at approval (base revision), in the harness and when capturing; the predicted repaired revision must equal the written revision | `test_a_patch_never_applies_to_another_revision`, `test_stale_or_unexpected_agent_edits_are_rejected` |
| Limits | Files, changed lines, patch bytes, proposals per case, LLM tokens per case, application wall clock; the patch must fit the sandbox argument limits | `test_limits_binary_and_existence_rules`, `test_llm_budget_zero_routes_to_human_review_without_any_provider_call` |
| No autonomous high-risk or prohibited repair | Deterministic risk evaluation; PROHIBITED never approvable; HIGH needs acknowledgement; no auto-approval setting exists | `test_prohibited_changes`, `test_prohibited_repairs_are_rejected_and_never_approvable`, `test_high_risk_needs_explicit_acknowledgement` |
| Agents cannot approve, apply or override | Read-only tools; no approval/apply route for agents; outputs validated (cited evidence, files read) and treated as untrusted | `test_recovery_tools_are_read_only`, `test_agents_cannot_read_another_projects_case` |
| Metered, bounded LLM use | Child agent runs use the metered client and usage ledger; budget enforcement applies (fail closed without a budget); per-case token cap | agent flow test (ledger entries), compose smoke (`NO_BUDGET_CONFIGURED` without a budget) |
| Quality Guardian authoritative; no false VERIFIED | `VERIFIED` only from `VERIFYING` and only with a completed gate-PASS run on the exact repaired revision (enforced in the transition itself); missing evidence → INCOMPLETE | `test_state_machine`, `test_concurrent_state_changes_are_compare_and_set`, `test_missing_evidence_never_yields_verified`, `test_outcomes` |
| Delegated verification approval is exact | Plan pre-approval only if revision, profile and every harness hash match the human-approved verification plan | `test_quality_delegation_must_match_exactly` |
| Fencing, concurrency, cancellation | Fenced step writes; compare-and-set state; cancellation stops runs and child runs | `test_a_stale_worker_cannot_move_the_case`, `test_cancellation_stops_pending_work` |
| Rollback preserves history | Restores files from the content store, verifies the base hash; proposals, approvals, patches, reports retained; admin only | `test_manual_rollback_restores_the_base_revision_and_preserves_history`, `test_regression_fails_verification_and_policy_rollback_restores` |
| Tenant isolation | Membership + project ownership on every route; agent tools scoped to the execution's project | `test_tenant_isolation`, `test_agents_cannot_read_another_projects_case` |
| Secret redaction | Context excerpts and file reads are redacted; secret-exposure cases never get a patch; secret-like material in a patch is PROHIBITED | `test_secret_exposure_goes_to_human_review`, `test_prohibited_changes` |
| Audit | Every state transition, approval, start and policy change is audited | flow tests (`AuditLog` assertions) |

## Residual risks

- **Approvers can approve a bad patch.** Diffs, risk reasons and verification plans are shown, but a person's judgement is still required; Quality Guardian then verifies only what its checks cover.
- **Tests run project code.** Verification executes the repaired project in the sandbox; contained by the sandbox, not made safe by the Recovery Engine.
- **LLM output is untrusted.** Hypotheses are labelled; planner edits pass deterministic validation, but a semantically wrong (yet valid, low-risk-looking) change can still be proposed; it cannot be applied without approval or verified without evidence.
- **Hook delivery is best-effort.** A crash between a child's commit and its wake-up leaves a step suspended until `POST /recovery/reconcile`.
