# Delivery Platform API (Phase 9)

Base path: `/v1/projects/{project_id}/delivery`.

**Access:**
- Every route needs `X-API-Key` and a platform user (`X-User-Id` under the `dev_header` development identity, which is unverified; see ADR-012).
- Project membership is checked everywhere. Ids from other projects return 404.

**Errors** are JSON: `{"code": "<snake_case>", "detail": "..."}`.

**Roles:**
- *member*: any project member;
- *admin*: owner or admin.

**Secrets:** no route accepts or returns a secret value.

## Capabilities and policy

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/capabilities` | member | What is actually available: repository providers (GitHub reads without a credential; writes and private repositories only with a credential reference and a secret provider), fake providers (`live: false`), `live_deployment_providers: []`, secret provider, build ecosystems (`python`, `wheels: false`), `force_push: false` |
| GET | `/policies` | member | Default, effective and versioned project policies |
| PUT | `/policies` | admin | New policy version `{"document": {...}}` (validated, audited) |

The policy document is `buildsphere.delivery-policy/1`. Unknown keys are refused.

| Key | Default |
|---|---|
| `allowed_repositories` | `[]` (none) |
| `allowed_branches` | `["buildsphere/*"]` |
| `allow_default_branch` | `false` |
| `allow_existing_branch` | `true` |
| `required_quality_profile` | `standard` |
| `allow_gate_waiver` | `false` |
| `require_verified_recovery` | `true` |
| `allow_deletions` | `false` |
| `allow_binary` | `false` (cannot be enabled) |
| `max_files` | 200 |
| `max_change_bytes` | 5 MiB |
| `allowed_targets` | `[]` |
| `allowed_environments` | `[]` |
| `build_limits` | `{wall_clock_seconds: 600, memory_mib: 1024}` |
| `deployment_timeout_seconds` | 600 |
| `version_policy` | `commit` (other values: `date`, `explicit`) |
| `explicit_version_pattern` | (semver-like) |

## Repositories

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/repositories` | admin | Connect `{"provider": "github" \| "fake", "owner", "name", "credential_ref"?, "seed_snapshot_id"? (fake only)}`. The provider is queried for identity, default branch and visibility; private repositories need a credential reference; token-looking values are refused (`token_not_allowed`) |
| GET | `/repositories` | member | List (`credential_ref_set`, never the reference itself) |
| GET | `/repositories/{id}` | member | One connection |
| GET | `/repositories/{id}/branches` | member | Branches from the provider (`protected`, `default`) |
| POST | `/repositories/{id}/revoke` | admin | Revoke; new cases are refused (`REPOSITORY_NOT_ACTIVE`) |

## Delivery cases

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/cases` | member (waiver: admin) | `{"quality_run_id", "repository_id", "recovery_case_id"?, "branch"?, "branch_mode": "new" \| "existing", "commit_message"?, "gate_waiver_reason"? (≥ 20 chars)}` → 202. Starts `repository_delivery@1` |
| GET | `/cases?state=&limit=&offset=` | member | List |
| GET | `/cases/{id}` | member | Case with approvals, releases, deployments |
| GET | `/cases/{id}/events` | member | State history |
| GET | `/cases/{id}/changeset?include_diffs=` | member | Stored change set (files, conflicts, problems, summary, diffs) and `verified` (hash recomputed) |
| POST | `/cases/{id}/approval` | admin | `{"decision": "approved" \| "rejected", "changeset_sha256", "note"?}`. Exact hash required (`changeset_mismatch`); wakes the waiting workflow |
| POST | `/cases/{id}/revalidate` | member | New validation run (before any commit); invalidates earlier change-set approvals |
| POST | `/cases/{id}/cancel` | admin | `{"reason"?}`. Cancels runs and sandbox children, invalidates approvals; a deployment already submitted to a provider is not undone |
| GET | `/cases/{id}/report?format=json\|markdown&kind=live\|repository\|release\|deployment` | member | Live or stored report (stored copies carry `X-Report-Sha256`) |
| GET | `/cases/{id}/reports` | member | Stored report artifacts |

**Rejection codes** (`failure_code` / `eligibility.problems[].code`):

| Group | Codes |
|---|---|
| Quality and recovery | `QUALITY_RUN_NOT_COMPLETED`, `SOURCE_REVISION_INVALID`, `QUALITY_PROFILE_INSUFFICIENT`, `QUALITY_GATE_NOT_PASSED`, `RECOVERY_NOT_VERIFIED` |
| Repository and branch | `REPOSITORY_NOT_AUTHORIZED`, `REPOSITORY_NOT_ACTIVE`, `BRANCH_NOT_AUTHORIZED`, `DEFAULT_BRANCH_NOT_ALLOWED`, `BRANCH_EXISTS`, `BRANCH_NOT_FOUND`, `EXISTING_BRANCH_NOT_ALLOWED` |
| Change set | `UNSAFE_PATH`/path codes, `SYMLINK_IN_TARGET`, `BINARY_NOT_SUPPORTED`, `SECRET_DETECTED`, `DELETIONS_NOT_ALLOWED`, `TOO_MANY_FILES`, `CHANGE_TOO_LARGE`, `NOTHING_TO_DELIVER` |

**Review and failure codes** (`NEEDS_HUMAN_REVIEW` / `FAILED`): `CONFLICTS_DETECTED`, `STALE_TARGET`, `QUALITY_GATE_CHANGED`, `COMMIT_VERIFICATION_FAILED`, `PUSH_REJECTED`, `PUSH_NOT_VERIFIED`, `APPROVAL_INVALID`, `SOURCE_INTEGRITY_FAILED`, plus provider codes.

## Releases

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/cases/{id}/releases` | admin | `{"version"? (explicit policy only), "notes"?}` → 202. The case must be `PUSHED`; duplicate identity or version → 409. Starts `release_workflow@1` |
| GET | `/releases` | member | List |
| GET | `/releases/{id}` | member | Release (`state`: draft, building, ready, approved, failed, cancelled; `artifact_sha256`, `provenance_artifact_id`) |
| GET | `/releases/{id}/provenance` | member | `buildsphere.provenance/1` (integrity-checked) |
| GET | `/releases/{id}/artifact` | member | The source archive (`application/gzip`), re-hashed against the release before it is served (`X-Artifact-Sha256`) |
| POST | `/releases/{id}/approval` | admin | `{"artifact_sha256", "note"?}`. Exact artifact hash; required before any production deployment |

## Targets, environments, secret references

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/targets` | admin | `{"name", "provider": "fake", "config": {...} (no secrets), "allowed_hosts": [...], "health_url"?}`. The health URL must be https on a registered host |
| GET | `/targets` | member | List |
| POST | `/environments` | admin | `{"name", "kind": "development" \| "staging" \| "production", "target_id", "config_ref"?, "requires_approval", "deployers": "admins" \| "members", "rollback": "manual" \| "automatic_on_failed_health"}`. Production must require approval by admins |
| GET | `/environments` | member | List |
| POST | `/secret-refs` | admin | `{"name", "environment_id", "provider": "dev_env" \| "vault", "locator"}`. `dev_env` takes only `env:BUILDSPHERE_DEV_SECRET_*` and only for development environments; `vault:` references are declarations that fail closed until a vault provider exists. Responses have `value: null` |
| GET | `/secret-refs` | member | List (references and access counts only) |
| DELETE | `/secret-refs/{id}` | admin | Delete a reference |

## Deployments

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/cases/{id}/deployments` | member for `deployers: members` environments, admin otherwise; production is always admin | `{"release_id", "environment_id"}` → 202. Starts `deployment_workflow@1` |
| GET | `/deployments?environment_id=` | member | List |
| GET | `/deployments/{id}` | member | Plan, plan hash, provider id, URL, status, health, approval, rollback links |
| POST | `/deployments/{id}/approval` | admin | `{"decision", "plan_sha256", "note"?}`. Exact plan hash (`plan_mismatch`). Rejection leaves the artifact deployable |
| POST | `/deployments/{id}/rollback` | admin | `{"reason"}`. Restores the previous verified deployment in the environment, verifies health, returns `limitations` (409 `rollback_target_missing` when there is none) |
| POST | `/deployments/{id}/health` | member | Re-run provider and HTTP health checks (no state change) |

## History and recovery

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/history?limit=` | member | Cases with their state histories |
| POST | `/reconcile` | admin | Wake steps whose decision or sandbox child already settled |

## Agent

`release_analyst@1` runs through the Agent Runtime API: `POST /v1/projects/{id}/agent-executions` with `{"agent_id": "release_analyst", "input": {"case_id": ...}}`. It has the read-only tools `delivery.get_case@1` and `delivery.read_diff@1`, is metered, and its output is advisory (`approves: false`).
