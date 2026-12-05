# Phase 9: Delivery Platform (completed, with deferred items)

**Goal:** move verified engineering results into repositories, releases and deployment environments safely. Only verified and authorized changes are delivered, and every step is traceable from source to deployment. Nothing pretends that an unavailable integration exists.

Decision: [ADR-018](../decisions/ADR-018-delivery-platform.md). Design: [`delivery-platform.md`](../architecture/delivery-platform.md). API: [`delivery-platform-api.md`](../api/delivery-platform-api.md). Security: [`DELIVERY_PLATFORM_SECURITY.md`](../security/DELIVERY_PLATFORM_SECURITY.md).

## Starting point (verified)

`main` and `origin/main` were at `f33a27b` (Phase 8), with CI green.

Reused, not duplicated:
- Boom: workflows, suspension, run-finished hooks, fencing, idempotent runs, cancellation, events;
- the Agent Runtime: registry, central permissions, metered client, evidence-checked outputs;
- Project Intelligence: verifying blob store, snapshots;
- the Assembly Sandbox: `create_execution`, workspaces, the fake runtime's emulators;
- Quality Guardian: runs, gate decisions, recorded input manifests, secret detectors;
- the Recovery Engine: path validation, baseline reconstruction, verified attempts and approvals;
- the artifact registry, the audit log and the identity boundary.

## Delivered

| Area | Deliverable |
|---|---|
| Cases and state | 22-state machine; compare-and-set updates; events, audit records and Boom events for every transition; stage-aware approvals |
| Eligibility | Deterministic: completed run, verified manifest reproducing the revision, profile minimum, gate PASS, VERIFIED recovery for exactly that revision, repository and branch allow lists, default/protected branch refusal |
| Gate waivers | Policy opt-in, owner/admin, reason ≥ 20 characters, audited on request and on use, shown in reports; never bypass secret scanning |
| Change transfer | Exact change set (snapshot base → verified revision) vs the target head via git blob ids; conflicts, already-applied paths, unsafe paths, symlinks/submodules, binary, secrets, deletions, limits; reviewable diffs; hash binding the full delivery intent |
| Repository writes | Dedicated branch (`buildsphere/delivery-<id>`) or fast-forward of an allowed branch; target head and gate re-checked after approval; commit verified object by object; remote head verified; never forced, never history-rewriting; delivery trailers in the commit message |
| Providers | `RepositoryProvider`, `DeploymentProvider` and `SecretProvider` protocols; GitHub adapter (REST git data API, no redirects, bounded, `force: false`); deterministic file-backed fake providers (refused in production) |
| Credentials and secrets | References only; `disabled` provider by default (fail closed; the only option in production); `dev_env` (non-production; `env:BUILDSPHERE_DEV_SECRET_*`; development environments only); values never stored, logged, reported or shown to agents |
| Releases | Deterministic identity (project, commit, revision); `commit` / `date` / `explicit` versions; notes generated from delivered evidence; approval bound to the artifact hash |
| Builds | Assembly Sandbox only (network none; gVisor in production); BuildSphere build harness (Python byte-compile + deterministic source archive); archive hash and every member re-verified against the revision; provenance document |
| Deployments | Development, staging and production environments over registered targets; plan hash; production needs an approved release and an explicit admin plan approval; idempotent submissions; deployed artifact hash checked |
| Health | Provider signal plus SSRF-guarded HTTPS check (registered hosts, public addresses only, pinned address, no redirects); `INCOMPLETE` → human review |
| Rollback | Manual (admin + reason) or automatic on failed health under environment policy; restores the previous verified deployment; health verified; limitations reported |
| Policies | Versioned project delivery policies (`buildsphere.delivery-policy/1`) with fixed non-relaxable rules |
| Boom | `repository_delivery@1`, `release_workflow@1`, `deployment_workflow@1`; approval and build steps suspend without holding workers; reconcile |
| Agent | `release_analyst@1` with read-only tools `delivery.get_case@1` and `delivery.read_diff@1` (`delivery.read`); metered, evidence-cited, `approves: false` |
| Reports | `buildsphere.delivery-report/1` JSON and Markdown preserving source → quality → recovery → approvals → change set → commit → artifact/provenance → deployment → health; fake integrations labelled |
| API | 39 routes under `/v1/projects/{id}/delivery` |
| Data | Migration `d1e2f3a4b5c6`: 12 additive tables, no secret values |
| Operations | Compose smoke `scripts/compose_delivery_smoke.py`; CI `sandbox-real` runs the delivery real-runtime build tests under gVisor |

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Delivery cases with a durable, audited state machine | ✅ | `test_state_machine_is_closed_and_complete`, `test_cancel_and_tenancy` |
| Bound to the exact verified revision, gate decision and recovery provenance | ✅ | `test_end_to_end`, `test_verified_repair_is_delivered_with_its_provenance` |
| Failing / blocked / incomplete gates block delivery; no agent override | ✅ | `test_failed_gate_blocks_delivery`, `test_eligibility_rules`, `test_release_analyst_is_read_only_metered_and_cannot_approve` |
| Explicit, audited, versioned-policy waiver | ✅ | `test_gate_waiver_needs_policy_admin_and_reason_and_is_audited` |
| Provider-neutral repository interface; GitHub adapter; fake adapter | ✅ | GitHub recorder tests, fake provider tests, flow tests |
| Live private-repository operations unavailable without secure credentials | ✅ | `DisabledSecretProvider`, `test_repository_connection_rules`, capabilities route |
| Safe change transfer (traversal, symlinks, binary, conflicts, stale targets, secrets, no silent deletes, reviewable diff) | ✅ | `test_changeset_*`, `test_conflicting_target_change_needs_human_review`, `test_target_moving_after_approval_invalidates_it`, `test_deletion_needs_policy`, `test_secret_in_change_blocks_transfer_even_under_a_waiver` |
| Dedicated delivery branch; default branch only with policy; never force push or rewrite history | ✅ | `test_default_branch_and_unlisted_branch_are_refused`, `test_existing_branch_is_fast_forwarded_only`, `test_github_*`, `test_fake_repository_is_fast_forward_only` |
| Commit SHA verified | ✅ | `verify_commit` in `test_end_to_end`, `test_unrelated_target_change_is_preserved` |
| Rejected push handled | ✅ | `test_rejected_push` |
| Releases with deterministic identity and policy versioning | ✅ | `test_release_versions_and_identity`, `test_duplicate_release_and_version_policy` |
| Builds only in the Assembly Sandbox; hash-verified artifacts with provenance | ✅ | `test_end_to_end`, `test_build_harness_in_a_real_sandbox`, `test_verified_revision_is_delivered_and_built_for_real` |
| Failed build handled | ✅ | `test_build_failure_marks_release_failed` |
| Deployment interface + fake adapter; no fake live deployments | ✅ | deployment tests; capabilities `live_deployment_providers: []`; reports label fake providers |
| Production requires explicit human approval | ✅ | `test_production_needs_approved_release_and_explicit_plan_approval` |
| Secret references; fail closed without a vault; dev references separated | ✅ | `test_secrets_fail_closed_without_a_provider`, `test_secret_references_reject_values_and_non_dev_scopes`, `test_production_refuses_fake_providers_and_dev_secrets` |
| Health verification with SSRF protection; INCOMPLETE when unavailable | ✅ | `test_health_*`, `test_http_health_check_uses_registered_hosts`, `test_health_unavailable_is_incomplete_not_success` |
| Failed health check handled; verified, authorized rollback with limitations | ✅ | `test_failed_health_check_then_automatic_rollback`, `test_manual_rollback_requires_previous_deployment`, `test_failed_health_without_previous_deployment_stays_failed` |
| Versioned tenant-scoped policies | ✅ | `put_policy` in every flow test; `test_unauthorized_repository_is_refused` |
| Three Boom workflows | ✅ | flow tests drive all three |
| Release Analyst: read-only, metered, cannot approve | ✅ | `test_release_analyst_*`, `test_delivery_tools_are_read_only` |
| Chained JSON and Markdown reports | ✅ | `test_stored_reports_preserve_the_chain` |
| Tenancy | ✅ | `test_cancel_and_tenancy`, `test_release_analyst_cannot_read_another_projects_case` |

## Honest limitations

- **No live deployment provider** is integrated. Deployments run only against the deterministic fake provider, and every report and the capabilities route say so.
- **No production vault or credential provider** has been selected:
  - in production the secret provider is `disabled`, so GitHub writes, private repositories and secret-using deployments fail closed;
  - the GitHub adapter is exercised only through a recording transport in CI. No live GitHub call is made, and no personal token is used.
- **Builds:**
  - Python only;
  - the artifact is a deterministic source archive. Wheels are not built, because the curated images have no offline build backend;
  - provenance is recorded but not signed.
- **Rollback** restores deployments only. It never reverts repository commits, migrations or external side effects.
- **Repairs** reach delivery only through a Quality Guardian run on the repaired revision. In the compose smoke the fake runtime yields no execution evidence, so that path needs an audited waiver, which is exactly what the smoke demonstrates.

## Deferred

- A vault or credential provider and a GitHub App;
- live deployment providers;
- pull-request creation;
- wheels and other ecosystems;
- signed provenance (SLSA);
- binary transfer;
- environment promotion workflows;
- repository-side rollback (revert deliveries);
- deployment provider polling for long-running deployments (the fake completes synchronously; real providers would need status polling with backoff).

## Test evidence

### Local (Windows 11, Docker Desktop; real runtime = runc `standard` profile, NOT gVisor)

| Check | Result |
|---|---|
| Delivery + agent inventory tests on the final code (`tests/delivery`, `tests/agents/test_agents_api.py`, `tests/agents/test_registry_and_policy.py`) | 122 passed, 2 skipped (the two opt-in real-runtime tests) |
| Real runtime, runc `standard`: `test_build_harness_in_a_real_sandbox` (final code) | 1 passed; the full real chain was skipped in the final run (needs the quality tool image, whose local registry was stopped to free memory) |
| Real runtime, runc `standard`, earlier in the session with the digest-pinned quality tool image | 2 passed: real Quality Guardian gate PASS -> delivery -> real sandbox build -> verified artifact (`test_verified_revision_is_delivered_and_built_for_real`) |
| Compose integration (Agent Runtime, Project Intelligence, Assembly Sandbox, Quality Guardian, Recovery Engine, Delivery Platform) on the final code | all six PASS |
| Alembic | upgrade -> check (no drift) -> downgrade base -> upgrade on disposable PostgreSQL 16 and SQLite |
| Lint / format / types | ruff baseline + strict: pass; format: pass; mypy: no issues (152 files) |
| Full suite, SQLite | an earlier run gave 907 passed / 19 skipped, but it **predates the final re-validation change**, so it is not final evidence; the final full-suite count is taken from CI |
| Full suite, disposable PostgreSQL 16 | **ABORTED** at about 86% (no failures up to that point): stopped by Claude Code because the machine was critically low on memory. Not a pass and not a failure; the final count is taken from CI |

### CI (GitHub Actions, Linux; real runtime = gVisor `runsc` `hardened` profile)

Run [47519617751](https://github.com/YushBytes/BuildSphere/actions/runs/47519617751) on `bd57155` (head of the Phase 9 commits): **all four jobs green**.

| Job / step | Result |
|---|---|
| Test suite on PostgreSQL 16 (incl. integration and migrated-schema tests) | 913 passed, 16 skipped |
| Test suite on SQLite | 908 passed, 18 skipped |
| Lint, types, dependency audit | ruff baseline + strict, format, mypy: pass; pip-audit: no known vulnerabilities |
| Real runtime, gVisor `runsc` `release-20261130.0`, `hardened` | sandbox 9 passed, quality 3 passed, recovery 2 passed, **delivery 2 passed** (real build harness; full real chain: Quality Guardian gate PASS -> delivery -> sandbox build -> verified artifact, with the digest-pinned tool image) |
| Docker image + compose integration | all six smokes PASS (agents, project intelligence, sandbox, quality, recovery, delivery) |
