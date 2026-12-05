# Delivery Platform Security (Phase 9)

Decision: [ADR-018](../decisions/ADR-018-delivery-platform.md). Design: [`delivery-platform.md`](../architecture/delivery-platform.md).

## Threat model (summary)

| Asset | Threat | Primary controls |
|---|---|---|
| Target repositories | Unverified or unauthorized changes; overwriting others' work; history loss | Eligibility (1–6), exact approval (7–9), conflict and stale-target detection (13–14), fast-forward only (16–18) |
| Credentials and secrets | Disclosure through storage, logs, reports, agents or tests | Reference-only boundary (21–25) |
| Deployment environments | Unapproved or wrong-artifact deployments; production without a human | Plan approval (26–28), artifact verification (19, 29) |
| Control-plane network | SSRF through health URLs | Health guard (30) |
| Build host | Project code escaping the build | Assembly Sandbox only (19) |
| Audit trail | Untraceable delivery | Events, audit, reports (31–33) |

**Identity caveat (ADR-012):** the `dev_header` identity is an unverified development stub. Role checks are only as strong as the identity in front of them.

## Controls

| # | Control | Implementation | Evidence |
|---|---|---|---|
| 1 | Only a completed Quality Guardian run on the exact revision is deliverable | `eligibility.evaluate` (`QUALITY_RUN_NOT_COMPLETED`); the case is bound to `quality_run_id` and `revision_sha256` | `test_eligibility_rules` |
| 2 | The source revision is re-verified from the recorded input manifest (hash + revision reproduction) | `source_manifest` | `test_end_to_end`, `SOURCE_REVISION_INVALID` unit |
| 3 | FAIL / BLOCKED / INCOMPLETE gates block delivery | `QUALITY_GATE_NOT_PASSED` | `test_failed_gate_blocks_delivery`, `test_eligibility_rules` |
| 4 | Gate waivers: policy opt-in + owner/admin + written reason + audited twice + reported | `create_case`, `ValidateHandler`, `delivery.gate_waiver.requested` / `.applied` | `test_gate_waiver_needs_policy_admin_and_reason_and_is_audited` |
| 5 | Repaired revisions need a VERIFIED recovery case for exactly that revision and run, with a valid approval | `recovery_facts` + eligibility | `test_verified_repair_is_delivered_with_its_provenance`, `test_unverified_repair_is_not_deliverable` |
| 6 | Repository and branch allow lists; the default or a protected branch needs explicit policy | eligibility (`REPOSITORY_NOT_AUTHORIZED`, `BRANCH_NOT_AUTHORIZED`, `DEFAULT_BRANCH_NOT_ALLOWED`) | `test_default_branch_and_unlisted_branch_are_refused`, `test_unauthorized_repository_is_refused` |
| 7 | No LLM or agent participates in eligibility, approval, waiver or deployment decisions | deterministic code paths; no agent route or tool | `test_delivery_tools_are_read_only`, `test_release_analyst_is_read_only_metered_and_cannot_approve` |
| 8 | Change-set approval binds the exact hash (case, revision, repository, branch, head, files, contents, message) and needs an admin | `changeset_hash`, `/cases/{id}/approval` | `test_changeset_approval_requires_admin_and_exact_hash` |
| 9 | Approvals are invalidated by a moved target, a changed gate, re-validation or cancellation | `invalidate_approvals` | `test_target_moving_after_approval_invalidates_it` |
| 10 | Unsafe paths refused (traversal, absolute, `.git`, credential files) | `checked_path` (shared with the Recovery Engine) | `test_changeset_refuses_unsafe_paths_symlinks_binary_secrets_and_deletes` |
| 11 | Symlinks or submodules at or above a target path refused | `SYMLINK_IN_TARGET` | same |
| 12 | Binary transfer not supported; secret-like values block the transfer, even under a waiver | `BINARY_NOT_SUPPORTED`, `SECRET_DETECTED` (Quality Guardian detectors; values never echoed) | same, `test_secret_in_change_blocks_transfer_even_under_a_waiver` |
| 13 | Conflicts detected through git blob ids; nothing is overwritten | `changeset.compute` → `CONFLICTS_DETECTED` | `test_conflicting_target_change_needs_human_review`, `test_changeset_conflicts_and_already_applied` |
| 14 | Stale targets detected before writing | `ApplyHandler` (`STALE_TARGET`) | `test_target_moving_after_approval_invalidates_it` |
| 15 | No silent deletions: excluded files are never deleted; deletions need policy | snapshot-stored files only; `DELETIONS_NOT_ALLOWED` | `test_deletion_needs_policy` |
| 16 | Dedicated delivery branch by default; never the default branch without policy | `buildsphere/delivery-<id>` | `test_end_to_end` (default branch untouched) |
| 17 | Never force push, never rewrite history | expected-head + parent checks; GitHub `force: false`; fakes enforce fast-forward | `test_github_commit_flow_and_fast_forward_only`, `test_github_refuses_non_fast_forward_and_unsafe_responses`, `test_fake_repository_is_fast_forward_only`, `test_existing_branch_is_fast_forwarded_only` |
| 18 | Commits verified object by object before the push; the remote head verified after | `verify_commit`, `PushHandler` | `test_end_to_end`, `test_unrelated_target_change_is_preserved` |
| 19 | Builds only in the Assembly Sandbox (network none, curated digest-pinned images, gVisor in production) | `BuildHandler` → `create_execution` | `test_build_harness_in_a_real_sandbox` (gVisor in CI) |
| 20 | Artifacts accepted only after the hash and every archived file match the revision; provenance recorded | `CollectHandler`, `build.read_archive` | `test_end_to_end`, `test_read_archive_refuses_unsafe_members`, `test_verified_revision_is_delivered_and_built_for_real` |
| 21 | Credentials and secrets are references, never values; token-looking references refused | models (no value columns), `connect_repository` | `test_repository_connection_rules`, `test_secret_references_reject_values_and_non_dev_scopes` |
| 22 | Fail closed without a secret provider (the default; the only option in production) | `DisabledSecretProvider` | `test_secrets_fail_closed_without_a_provider`, `test_secret_providers_fail_closed_and_enforce_the_dev_prefix` |
| 23 | Development references are separated: prefix `BUILDSPHERE_DEV_SECRET_` only, development environments only, refused in production | `DevEnvSecretProvider`, `/secret-refs`, `config._delivery` | same, `test_production_refuses_fake_providers_and_dev_secrets` |
| 24 | Secret values never stored, logged, reported, emitted or shown to agents; cleared after use | `DeployHandler` (`secrets.clear()`), reports and tool outputs exclude them | `test_end_to_end` (value absent from report), `test_fake_deployments_are_idempotent_and_verify_artifacts`, `test_release_analyst_is_read_only_metered_and_cannot_approve` |
| 25 | Fake providers are development/test only and labelled in every report; refused in production | `DELIVERY_FAKE_PROVIDERS`, `report_document.integrations` | `test_production_refuses_fake_providers_and_dev_secrets`, `test_end_to_end` |
| 26 | Production always needs an approved release and an explicit admin approval of the exact plan hash | `create_deployment`, `/deployments/{id}/approval`, environment validation | `test_production_needs_approved_release_and_explicit_plan_approval`, `test_secret_references_reject_values_and_non_dev_scopes` |
| 27 | Who can deploy where is environment policy (members or admins); production is admin-only | `create_deployment` route | `test_member_can_deploy_to_member_environment`, production test |
| 28 | Deployments are idempotent (one provider deployment per BuildSphere deployment) | idempotency key `delivery-deploy:<id>` | `test_fake_deployments_are_idempotent_and_verify_artifacts` |
| 29 | The deployed artifact must equal the approved artifact hash | `DeployHandler` (`ARTIFACT_INTEGRITY_FAILED`, `DEPLOYED_ARTIFACT_MISMATCH`) | fake provider hash check unit |
| 30 | Health checks are SSRF-guarded (https, registered hosts, public addresses only, pinned address, no redirects, bounded); no check means INCOMPLETE | `health.validate_url`, `pinned_https_get`, `run_health` | `test_health_url_validation`, `test_health_refuses_non_public_resolution`, `test_health_refuses_ip_literals_and_redirects_and_pins_address`, `test_health_unavailable_is_incomplete_not_success`, `test_http_health_check_uses_registered_hosts` |
| 31 | Rollback is authorized (admin + reason, or environment policy), verified, and honest about limitations | `perform_rollback`, `ROLLBACK_LIMITATIONS` | `test_failed_health_check_then_automatic_rollback`, `test_manual_rollback_requires_previous_deployment` |
| 32 | Compare-and-set state, fenced step writes, idempotent runs | `transition`, `_fenced`, idempotency keys | state machine units; concurrency via the Boom fencing tests |
| 33 | Complete traceability: events, audit records, stored JSON/Markdown reports preserving source → quality → recovery → approval → commit → artifact → deployment → health | `delivery_events`, `audit.record`, `store_report` | `test_stored_reports_preserve_the_chain`, `test_cancel_and_tenancy` |

## Tenancy

- Every row carries `organization_id`/`project_id`; every route resolves ids within the caller's project, and other projects' ids return 404.
- Agent tools check the execution's project and organization.

Tests: `test_cancel_and_tenancy`, `test_release_analyst_cannot_read_another_projects_case`.

## GitHub adapter

- The token is sent only in the `Authorization` header. It never appears in errors (all messages are fixed strings) and is never logged.
- Only `/repos/{owner}/{repo}` endpoints of validated names can be called.
- Redirects are not followed; responses are capped at 16 MiB; truncated trees are refused.
- Without a token, any non-GET call is refused before a request is made.

## Residual risks and deferred work

- No verified authentication (ADR-012). No production vault or GitHub App, so live repository writes are unavailable in production.
- No live deployment provider is integrated.
- Provenance is recorded but not signed (no SLSA attestation).
- Rollback cannot undo data migrations or external side effects.
- Build artifacts are source archives; wheels and other ecosystems are not built.
- The `dev_env` secret provider reads process environment variables (development only).
