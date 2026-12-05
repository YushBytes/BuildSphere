# Delivery Platform (Phase 9)

Decision: [ADR-018](../decisions/ADR-018-delivery-platform.md). API: [`delivery-platform-api.md`](../api/delivery-platform-api.md). Security: [`DELIVERY_PLATFORM_SECURITY.md`](../security/DELIVERY_PLATFORM_SECURITY.md).

The Delivery Platform moves a **verified** result into a repository, a release and a deployment environment. Verified means a Quality Guardian gate on the exact revision and, for repairs, a VERIFIED recovery case. Every step needs an exact, recorded authorization, and the whole chain stays traceable.

```
Quality Guardian run (gate PASS, input manifest) ──┐
Recovery case (VERIFIED, optional) ─────────────────┤
                                                    ▼
repository_delivery@1   validate ─► approval ─► apply ─► commit ─► push ─► report
                           │  eligibility (deterministic)      │  verified object by object
                           │  change set vs target head        │  fast-forward / new branch only
                           ▼                                    ▼
                    AWAITING_APPROVAL (change-set hash)       PUSHED
                                                    │
release_workflow@1      prepare ─► build (Assembly Sandbox, network none) ─► collect ─► report
                                                    │  archive hash + every member re-verified, provenance
                                                    ▼
deployment_workflow@1   plan ─► approval (production: always) ─► deploy ─► verify ─► report
                                                    │  secret refs resolved at use (fail closed)
                                                    ▼  provider + SSRF-guarded HTTP health
                                             SUCCEEDED / FAILED → ROLLING_BACK → ROLLED_BACK
```

## Package layout

| Module | Responsibility |
|---|---|
| `src/delivery/contracts.py` | 22 states, transitions, request models, errors |
| `src/delivery/policy.py` | Versioned delivery policy (`buildsphere.delivery-policy/1`) and fixed rules |
| `src/delivery/models.py` | 12 tables (migration `d1e2f3a4b5c6`) |
| `src/delivery/eligibility.py` | Deterministic eligibility rules |
| `src/delivery/changeset.py` | Change-set computation, conflicts, validation, diffs, hash |
| `src/delivery/providers.py` | `RepositoryProvider`, `DeploymentProvider`, `SecretProvider` protocols; git blob ids |
| `src/delivery/github.py` | GitHub adapter (REST git data API) and the repository provider factory |
| `src/delivery/fakes.py` | Deterministic file-backed fake repository and deployment providers (dev/test only) |
| `src/delivery/credentials.py` | Credential/secret boundary: `disabled` (default) and `dev_env` (non-production) |
| `src/delivery/release.py` | Release identities, versions, notes |
| `src/delivery/build.py` | Sandbox build harness (Python source archive), archive verification, fake-runtime emulator |
| `src/delivery/health.py` | SSRF-guarded HTTPS health checks |
| `src/workflows/delivery.py` | State transitions, Boom handlers, rollback, reports, cancellation, wake-up, reconcile |
| `src/workflows/delivery_api.py` | 39 routes under `/v1/projects/{id}/delivery` |
| `src/workflows/delivery_tools.py` | Read-only agent tools for the Release Analyst |

## Delivery case lifecycle

| From | To |
|---|---|
| CREATED | VALIDATING, FAILED, CANCELLED |
| VALIDATING | READY, REJECTED, NEEDS_HUMAN_REVIEW, FAILED, CANCELLED |
| READY | AWAITING_APPROVAL, VALIDATING, CANCELLED |
| AWAITING_APPROVAL | APPROVED, REJECTED, VALIDATING, CANCELLED |
| APPROVED | PREPARING (repository stage), DEPLOYING (deployment stage), FAILED, VALIDATING, CANCELLED |
| PREPARING | REPOSITORY_UPDATED, FAILED, NEEDS_HUMAN_REVIEW, CANCELLED |
| REPOSITORY_UPDATED | COMMITTED, FAILED, NEEDS_HUMAN_REVIEW, CANCELLED |
| COMMITTED | PUSHED, FAILED, NEEDS_HUMAN_REVIEW, CANCELLED |
| PUSHED | RELEASE_PREPARED, CANCELLED |
| RELEASE_PREPARED | BUILDING, PUSHED, CANCELLED |
| BUILDING | ARTIFACT_READY, FAILED, CANCELLED |
| ARTIFACT_READY | AWAITING_APPROVAL, DEPLOYING, RELEASE_PREPARED, CANCELLED |
| DEPLOYING | DEPLOYED, FAILED, NEEDS_HUMAN_REVIEW, CANCELLED |
| DEPLOYED | VERIFYING, FAILED, CANCELLED |
| VERIFYING | SUCCEEDED, FAILED, NEEDS_HUMAN_REVIEW, CANCELLED |
| SUCCEEDED | AWAITING_APPROVAL, DEPLOYING, ROLLING_BACK |
| FAILED | ROLLING_BACK, CANCELLED |
| NEEDS_HUMAN_REVIEW | VALIDATING, ROLLING_BACK, REJECTED, CANCELLED |
| ROLLING_BACK | ROLLED_BACK, FAILED, NEEDS_HUMAN_REVIEW |
| ROLLED_BACK | AWAITING_APPROVAL, DEPLOYING, CANCELLED |
| REJECTED | VALIDATING, AWAITING_APPROVAL, DEPLOYING (after a rejected deployment plan), CANCELLED |
| CANCELLED | — |

The case's `stage` (`repository` → `release` → `deployment`) disambiguates `AWAITING_APPROVAL`/`APPROVED`.

Every transition:
- is a compare-and-set on `(state, state_version)`, so a stale worker or a concurrent decision loses (`StaleState`) and its task is cancelled;
- appends a `delivery_events` row with actor, reason and details;
- writes an audit record `delivery.case.<state>`;
- emits `DELIVERY_STATE_CHANGED` on the Boom run.

## Source and change set

- **Source:** the quality run's recorded input manifest (`quality_input_manifest` artifact, path, sha256 and size per file). It must hash-verify and reproduce `quality_runs.revision_sha256` (the workspace revision hash).
- **Base:** the stored files of the snapshot the run started from.
- **Target:** the branch head now. For a new branch this is the default branch head; for an existing branch, its own head.

| Base vs source | Target vs base | Result |
|---|---|---|
| unchanged | — | not part of the change set |
| changed | target = base | `pending` (will be written) |
| changed | target = new content | `already_applied` |
| changed | target differs | **conflict** → `NEEDS_HUMAN_REVIEW`, nothing written |

Content is compared through **git blob ids** (`sha1("blob <len>\0" + data)`), so remote trees can be compared without downloading files. Every pending file's content is re-read from the verifying blob store, and its git id is checked again at `apply` and at `commit`.

## Repository write sequence

1. **apply** (`APPROVED → PREPARING → REPOSITORY_UPDATED`):
   - a valid approval must exist for the exact change-set hash, and the stored change set must still hash to it;
   - the gate decision must be unchanged;
   - the target head must be unchanged, and the new branch must not have appeared;
   - content is re-verified.
2. **commit** (`→ COMMITTED`): `create_commit(base = approved head)`. The new commit's parents must be exactly `(approved head,)`. Every pending path must have the approved git blob id, deleted paths must be absent, and **no other path may differ** from the head tree.
3. **push** (`→ PUSHED`):
   - a new branch is created (refused if it now exists), or the existing branch is fast-forwarded with `expected_sha`; a retry that finds the branch already at the commit is a no-op;
   - afterwards the branch head must equal the commit;
   - a provider rejection ends in `FAILED` with `PUSH_REJECTED`. Nothing is ever forced.

## Release and build

- `create_release` (owner/admin, case `PUSHED`) computes the identity and version and refuses duplicates, then starts `release_workflow@1`.
- **prepare:** checks that the commit exists at the provider and rebuilds a workspace from the verified manifest (`recovery.baseline.from_quality_run`).
- **build:** runs `bsq/delivery.build@1` as an Assembly Sandbox job:
  - network none, curated digest-pinned image, policy limits, purpose `build`;
  - the harness refuses symlinks, hard links and non-regular files, byte-compiles `.py` files in memory, and writes `build/source.tar.gz` (deterministic: sorted members, mtime 0, uid/gid 0, normalized modes, gzip mtime 0), `build/manifest.json` and `build/report.json`;
  - the step suspends until the job settles.
- **collect:**
  - the job must have completed with exit code 0 and the report must be ok;
  - the archive hash must equal the reported hash, its size must be within limits, and its members must be regular files with safe names;
  - the archived `{path: sha256}` must **equal the verified revision manifest**;
  - then the provenance document is written and the release becomes `ready`.

## Deployment

- `create_deployment` checks that:
  - the case is deployable (`ARTIFACT_READY`/`SUCCEEDED`/`ROLLED_BACK`, or `REJECTED` at the deployment stage);
  - the release is ready, and approved for production;
  - environment and target are in the policy allow lists and the target validates;
  - no other deployment to the environment is in progress.

  It then records a plan (`buildsphere.deployment-plan/1`) and its hash.
- **plan:** production or `requires_approval` moves the case to `AWAITING_APPROVAL` (deployment stage); otherwise the deployment is approved by environment policy, and that fact is recorded.
- **deploy:**
  - re-checks the approval (exact plan hash and deployment) and re-verifies the artifact bytes against `artifact_sha256`;
  - resolves the environment's secret references through the secret provider (access counted, values cleared after the call);
  - submits with the idempotency key `delivery-deploy:<id>`. The provider must report the approved artifact hash.
- **verify:** runs provider health plus the optional HTTP check.

  | Health | Result |
  |---|---|
  | PASS | `SUCCEEDED` |
  | INCOMPLETE | `NEEDS_HUMAN_REVIEW` |
  | FAIL | `FAILED`, then automatic rollback if the environment says so and a previous verified deployment exists |

## Rollback

`perform_rollback` requires the deployment to be the case's current one, the case to be `SUCCEEDED`, `FAILED` or `NEEDS_HUMAN_REVIEW`, and a previous `succeeded` deployment in the same environment. It then:
1. moves the case to `ROLLING_BACK` and calls the provider's rollback;
2. records a `rollback` deployment row and verifies its health;
3. ends in `ROLLED_BACK` if healthy, otherwise `NEEDS_HUMAN_REVIEW`.

The limitations are recorded on the row and in reports.

## Reports

`report_document` (`buildsphere.delivery-report/1`) contains:
- the case;
- the **chain**: source, quality, recovery, eligibility, waiver, approvals, repository (change set, files, commit, push), releases (artifact, provenance), deployments (environment, target, state, health);
- the integrations used, with fake providers labelled "NOT a live …";
- limitations and history.

Each workflow stores JSON and Markdown copies as artifacts (`delivery_reports`); `kind=live` renders on demand.

## Wake-up and recovery

- Approval steps raise `TaskSuspended`, with a predicate that keeps them parked while the case is `AWAITING_APPROVAL`. The approval routes call `release_waiting` after committing.
- Build steps wait on the sandbox child run; the run-finished hook calls `wake` after commit.
- `reconcile` releases anything whose decision or child already settled.

## Fake providers

`FakeRepositoryProvider` and `FakeDeploymentProvider` keep JSON state under `WORKSPACE_ROOT/fake-providers`, so API and worker processes share it. They implement the semantics real providers must honour: fast-forward-only updates with an expected head, idempotent submissions, artifact hash checks and explicit rollback support. Tests can inject failures. They are refused when `ENVIRONMENT=production`, and every report says when they were used.
