# Phase 7: Quality Guardian (completed, with deferred items)

**Goal:** decide whether a project or change meets defined engineering requirements from actual execution evidence and deterministic analysis, reproducibly and honestly about what was not verified. A task is successful only when independent verification produces sufficient evidence.

Decision: [ADR-016](../decisions/ADR-016-quality-guardian.md). Design: [`quality-guardian.md`](../architecture/quality-guardian.md). API: [`quality-guardian-api.md`](../api/quality-guardian-api.md). Security: [`QUALITY_GUARDIAN_SECURITY.md`](../security/QUALITY_GUARDIAN_SECURITY.md).

## Starting point (verified)

`main` and `origin/main` at `add74fd` (Phase 6), CI green. Reused, not duplicated: Boom (gates, suspension, fencing, retries, cancellation, events), the Assembly Sandbox (`create_execution`, job contract 1.1, workspaces, approvals, cleanup, reconciliation), Project Intelligence (snapshots, blob store, inventory, analyzers, dependency parsing, import graph, secret patterns), the artifact registry, the Agent Runtime (registry, permissions, metering, evidence-checked outputs), the identity boundary and audit log.

## Delivered

| Area | Deliverable |
|---|---|
| Contracts | Check statuses (conclusive / neutral / no evidence / blocked), severities, confidence, evidence kinds, stable fingerprints, run request (exactly one immutable input) |
| Inputs | Private verification workspace frozen at the requested snapshot or workspace revision; blobs re-verified at `init` |
| Profiles | `quick@1`, `standard@1`, `comprehensive@1`; versioned admin overrides; resolved profile stored per run |
| Planning | Ecosystem/framework detection; per-check status and reason; exact sandbox requests; `plan_sha256`; owner/admin plan approval |
| Execution | Versioned harnesses (Python build, pytest, unittest, ruff, ruff format, mypy, Alembic) as Assembly Sandbox jobs; curated tool image `docker/quality-tools`; results parsed from JUnit XML / harness JSON / ruff JSON / mypy output |
| Static checks | Secrets (redacted), SAST (Python AST indicators; JS/config heuristics), dependency vulnerabilities (offline OSV bundle; PEP 440/SemVer/numeric ordering; lockfiles incl. transitive), API contract (+ OpenAPI JSON, baseline compatibility), migration graph (Alembic, Django, Flyway), architecture policy, accessibility (static), performance signals |
| Evidence | Checks, findings with lifecycle (`new`/`existing`/`suppressed`/`accepted_risk`), evidence records with artifact hashes, resource accounting, flaky-test signals |
| Gate | Deterministic FAIL > BLOCKED > INCOMPLETE > NOT_APPLICABLE > PASS; secondary, non-authoritative score; re-evaluation after audited waivers |
| Reports | JSON + Markdown artifacts with verified-fact / indicator / inference / missing-evidence classification and reproduction data |
| Boom | `quality_verification@1` (init, plan, approval gate, 4 execution families, 6 static families, performance, evidence, gate, report, cleanup); run-finished hook + post-commit wake-up; reconcile |
| Agents | Quality Analyst (read-only tools `quality.get_summary@1`, `quality.list_findings@1`; must cite ids and echo the gate) |
| API | 25 routes under `/v1/projects/{id}/quality` |
| Data | Migration `b9c0d1e2f3a4`: 8 additive tables |
| Operations | Compose smoke `scripts/compose_quality_smoke.py`; CI `sandbox-real` builds the tool image, pins it by digest and runs the quality tests under gVisor |

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Versioned quality profiles | ✅ | `test_profiles_capabilities_and_policies`, `test_profile_overrides_are_explicit` |
| Runs tied to immutable inputs | ✅ | `test_workspace_input_is_frozen_at_the_requested_revision`, `test_tampered_input_blocks_the_run` |
| Build verification | ✅ (Python) | `test_build_lint_format_and_typecheck_parsing`; real `test_real_build_and_unittest_in_the_base_image`, `test_real_build_and_test_failures_are_reported_with_evidence` |
| Test execution and structured parsing | ✅ (pytest, unittest; JUnit XML) | `test_junit_parsing_counts_failures_skips_and_collection_errors`, `test_malformed_and_inconsistent_reports_never_pass`, `test_environment_failures_are_distinguished_from_test_failures`, real tests |
| Lint and formatting | ✅ (ruff, tool image) | unit parsing tests; real `test_real_pytest_ruff_mypy_and_disposable_migrations_in_the_tool_image` |
| Type checking | ✅ (mypy, tool image) | as above |
| Dependency vulnerabilities (documented ecosystems) | ✅ with an operator-installed advisory bundle | `test_vulnerable_unaffected_and_transitive_dependencies`, `test_missing_lockfile_and_ranges_are_unknown`, `test_unavailable_feed_is_scan_incomplete`, `test_uncovered_ecosystem_and_unsupported_lockfile_are_unknown` |
| Secret scanning with redaction | ✅ | `test_secrets_are_detected_with_location_and_never_stored`, `test_secret_findings_are_redacted_and_waivers_need_admin_reason_and_audit`, compose smoke |
| Static security analysis | ✅ (indicators/heuristics, not confirmed vulnerabilities) | `test_sast_rules_with_accurate_lines_and_honest_classification` and siblings |
| API contract verification | ✅ (static) | `test_api_duplicates_openapi_validation_and_baseline_compatibility` |
| Migration verification on disposable databases | ✅ (Alembic on SQLite inside the sandbox) | `test_migration_graph_consistency`, `test_migration_runtime_requires_a_disposable_database`, real tool-image test |
| Architecture policy checks | ✅ | `test_architecture_policy_violations_with_evidence`, `test_default_policy_only_recommends_and_invalid_policy_is_an_error` |
| Accessibility and performance (where supported) | ✅ static / run signals; limitations documented | `test_accessibility_static_checks`, comprehensive end-to-end test |
| Evidence and finding persistence | ✅ | end-to-end, lifecycle and comparison tests |
| Correct gate decisions; no false PASS | ✅ | `test_gate_outcomes`, `test_score_never_hides_a_failure`, `test_missing_tools_and_reports_never_pass`, `test_missing_advisory_database_makes_the_run_incomplete_not_clean`, compose smoke |
| Reports stored as artifacts | ✅ | end-to-end test (hash-verified), compose smoke |
| All project execution in the Assembly Sandbox | ✅ | architectural guard tests; every execution check has a sandbox job |
| Production verification enforces gVisor | ✅ (inherited configuration rule) | sandbox configuration tests; CI `sandbox-real` (hardened) |
| Boom owns orchestration | ✅ | workflow tests (suspension, wake-up, reconcile, fencing, cancellation) |
| Agent explanations cannot override results | ✅ | `test_quality_analyst_explains_with_evidence_and_cannot_override_the_gate`, `test_quality_tools_are_read_only` |
| Multi-tenant security | ✅ | `test_tenant_isolation`, `test_agents_cannot_read_another_projects_quality_run` |
| PostgreSQL and SQLite migrations | ✅ | round trip with `alembic check`, both engines |
| Real sandbox integration | ✅ locally (runc) and in CI (gVisor) | see below |

## Test evidence

### Local

| Check | Result |
|---|---|
| Full suite, SQLite | 769 passed, 14 skipped (12 opt-in real-runtime tests; 2 PostgreSQL-integration tests that need `TEST_DATABASE_URL`) |
| Full suite, PostgreSQL 16 (disposable container, incl. PostgreSQL-integration tests) | 774 passed, 12 skipped (all 12: opt-in real-runtime tests) |
| Alembic `upgrade head` → `check` → `downgrade a8b9c0d1e2f3` → `downgrade base` → `upgrade head` → `check` | PostgreSQL and SQLite: clean, no drift |
| Real runtime, **standard** profile (runc, Docker Desktop 29.8.0) | Quality: 3 passed (base image: real compile + unittest; failures located at file/line; tool image built from `docker/quality-tools`, pushed to a throwaway local registry and pinned by digest: real pytest JUnit, ruff F401 at `app/core.py:1`, mypy error at `app/core.py:9`, Alembic upgrade/downgrade/re-upgrade on a disposable SQLite database) |
| Compose smoke (agents, project intelligence, sandbox, **quality**) | All four PASS (PostgreSQL + worker process, fake LLM + fake runtime, empty env file) |
| ruff baseline, strict, format; mypy (118 files) | Clean |

gVisor is not installed on the development host; the **hardened** profile is verified only in CI.

### GitHub Actions (run 47393475424, commit `ab488d8`, all jobs green)

| Job | Result |
|---|---|
| Tests | PostgreSQL 16: 775 passed, 12 skipped (including the PostgreSQL-integration tests); SQLite: 770 passed, 14 skipped |
| Lint, types, dependency audit | ruff baseline and strict pass; 176 files formatted; mypy: no issues in 118 files; pip-audit: no known vulnerabilities |
| Docker image build + compose integration | `PASS` for agent runtime, project intelligence, assembly sandbox and **quality guardian** |
| Real runtime (**hardened** profile) | gVisor `runsc release-20261130.0` on `ubuntu-latest`: Assembly Sandbox probes 9 passed; Quality Guardian 3 passed: real byte-compilation and unittest in the base image, build/test failures located at file and line, and with the curated tool image built from `docker/quality-tools` and pinned by digest: pytest JUnit results, ruff F401 at `app/core.py:1`, mypy error at `app/core.py:9`, Alembic upgrade → downgrade → re-upgrade on a disposable SQLite database |

The first run of this phase (47391069221, `cdbbda3`) passed lint/types/audit, both test suites and the compose job. In the gVisor job the base-image quality tests passed, but the tool-image test failed: the comprehensive profile asks for 4 CPUs, Docker refuses `--cpus` above the host's CPU count, and this private repository's runners have 2. Fixed in `ab488d8`: the Docker backend caps the CPU ceiling at the daemon's CPU count (read in `verify()`, recorded as `cpu_applied`; `test_cpu_limit_is_capped_at_the_hosts_cpu_count`). The local suite counts above were taken before that commit added its unit test.

This is evidence from a CI runner, not an independent security assessment.

## Deferred (not implemented)

- Execution checks for JavaScript/TypeScript, Java, Go, Rust and .NET (toolchain images, offline dependency caches); these ecosystems are detected and reported as not supported.
- Network-backed vulnerability feeds and license metadata; the advisory bundle is operator-installed and offline.
- Runtime API tests against a running service; non-SQLite disposable databases (PostgreSQL/MySQL inside the sandbox).
- Browser-based accessibility scans; benchmarks and repeated performance measurement.
- YAML OpenAPI validation (no YAML parser is bundled).
- CI/PR integration and delivery gates (Phase 9); any automatic repair (Phase 8).
- External security assessment.
