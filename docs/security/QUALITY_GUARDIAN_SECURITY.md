# Quality Guardian security (Phase 7)

**Scope:** verifying untrusted project code and reporting results. Design: [quality-guardian.md](../architecture/quality-guardian.md), [ADR-016](../decisions/ADR-016-quality-guardian.md). Execution isolation is the Assembly Sandbox's: [ASSEMBLY_SANDBOX_SECURITY.md](ASSEMBLY_SANDBOX_SECURITY.md).

> **Honest status.**
> - Project code executes only as Assembly Sandbox jobs. In production that means gVisor `runsc` (`hardened`), enforced by configuration. The three quality end-to-end tests passed under gVisor `release-20261130.0` in the CI `sandbox-real` job (run 47393475424; see [PHASE_7](../phases/PHASE_7_QUALITY_GUARDIAN.md#test-evidence)). That is a GitHub-hosted runner, not a production host.
> - No external assessment has been done. Quality Guardian does not provide complete security, accessibility or performance coverage, and its static findings are indicators, not confirmed vulnerabilities.

## Controls

| Requirement | Control | Evidence |
|---|---|---|
| Project code only in the sandbox | Execution checks create `sandbox_execution@1` jobs through `create_execution`; Quality Guardian modules import no `subprocess`, `socket` or HTTP client and call no `eval`/`exec`. Harnesses are text in `src/quality/harness.py`, executed only inside the job container | `test_quality_guardian_never_starts_processes_or_opens_network_connections`, `test_execution_checks_only_reach_project_code_through_the_sandbox`, existing `test_only_the_sandbox_backend_starts_processes` |
| gVisor in production | Inherited: production refuses `fake` and non-`hardened` sandboxes at startup; each job records its runtime profile | Sandbox config tests; real tests assert `runtime_profile` |
| No network, no host env, no BuildSphere secrets or databases | Every planned request has `network: none`; environment limited to `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`, `CI`; no connection strings are passed. The migration harness sets its *own process* database URL to a SQLite file under `/tmp` in the container | Plan tests; `test_plan_approval_is_bound_to_the_exact_plan_and_needs_an_admin`; `test_migration_runtime_requires_a_disposable_database` |
| Disposable databases only | Runtime migration results are discarded unless the harness reports `disposable: true`; the database lives and dies with the container | `test_migration_runtime_requires_a_disposable_database`, real tool-image test |
| Approved, exact execution | `plan_sha256` covers every request (image, argv incl. harness bytes, limits, outputs). Owner/admin approval must echo it; family tasks re-check before submitting; each job is bound to its spec hash | `test_plan_approval_is_bound_to_the_exact_plan_and_needs_an_admin`, `test_a_tampered_plan_is_not_executed`, `test_plan_hash_binds_every_request`, `test_harness_commands_fit_the_contract_and_decode_to_the_reviewed_source` |
| Immutable inputs | Private verification workspace frozen at the requested revision; `init` re-hashes every blob; jobs bind the revision | `test_workspace_input_is_frozen_at_the_requested_revision`, `test_tampered_input_blocks_the_run` |
| Bounded output | Sandbox limits (time, CPU, memory, pids, disk, output bytes, log bytes) per profile; harness output tails capped at 64 KiB; test cases capped at 2000 per run, findings at `QUALITY_MAX_FINDINGS` | Sandbox tests; `test_logs_are_bounded_and_redacted_in_findings` |
| Untrusted reports | Harness JSON is parsed as data; JUnit XML with DTD/entities is refused; inconsistent or unparseable reports become `error` | `test_malformed_and_inconsistent_reports_never_pass` |
| Secret redaction | Detected values are never stored; text copied from logs into findings/reports goes through `redact()`; fingerprints never derive from values; events carry no values | `test_secrets_are_detected_with_location_and_never_stored`, `test_secret_findings_are_redacted_and_waivers_need_admin_reason_and_audit`, compose smoke |
| No vulnerability fabrication | Advisories only from the configured bundle; no bundle → `SCAN_INCOMPLETE`; unknown versions stay unknown; unrated advisories are labelled | `test_vulnerable_unaffected_and_transitive_dependencies`, `test_missing_lockfile_and_ranges_are_unknown`, `test_unavailable_feed_is_scan_incomplete` |
| No false PASS | Gate precedence FAIL > BLOCKED > INCOMPLETE > NOT_APPLICABLE > PASS; required checks without evidence → INCOMPLETE; score is non-authoritative | `test_gate_outcomes`, `test_score_never_hides_a_failure`, `test_missing_tools_and_reports_never_pass`, compose smoke |
| Authorized waivers | Owner/admin, reason, audit; no accepted risk for critical findings; no agent route or tool | `test_secret_findings_are_redacted_and_waivers_need_admin_reason_and_audit`, `test_critical_findings_cannot_be_accepted_as_risk`, `test_quality_tools_are_read_only` |
| Agents cannot override | Read-only tools; output must echo the deterministic gate (`changes_gate_decision: false`); metered through the usage ledger | `test_quality_analyst_explains_with_evidence_and_cannot_override_the_gate` |
| Tenant isolation | Every route checks membership and project ownership; agent tools scope to the execution's project and organization | `test_tenant_isolation`, `test_agents_cannot_read_another_projects_quality_run` |
| Stale workers | All writes fenced | `test_a_stale_worker_cannot_record_check_results` |
| Cancellation and cleanup | Cancel stops child jobs (compare-and-set); cleanup verifies jobs finished and runtime resources removed, retires the verification workspace | `test_cancellation_stops_sandbox_jobs`, end-to-end test |
| No source modification | Harnesses never write to the source copy beyond the sandbox's own scratch copy; formatters run with `--check`; nothing is written back to workspaces or snapshots | Harness source; end-to-end tests |

## Residual risks

- **Tests run project code.** That is the point of verification; it is contained by the sandbox, not made safe by Quality Guardian. Keep the sandbox host dedicated (ADR-015).
- **The curated tool image is a supply-chain input.** It is pinned by digest and built from pinned versions; operators must rebuild it to take security updates and re-pin.
- **Advisory freshness is the operator's responsibility.** The bundle records its version and generation time; stale bundles miss new advisories.
- **Static analysis has false positives and false negatives.** Findings are labelled by basis; suppression requires a reason and is audited.
- **Hook delivery is best-effort.** A crash between a sandbox run's commit and its wake-up leaves a family suspended until `POST /quality/reconcile` (or the next suspension check) resumes it.
