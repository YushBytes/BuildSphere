# ADR-018: Delivery Platform: verified, authorized, traceable repository delivery, releases and deployments

- **Status:** Accepted (2026-12-05).
- **Context:** Phase 9 must move a verified engineering result into a repository, a release and a deployment environment. Constraints:
  - only verified work may be delivered: a Quality Guardian gate (ADR-016) on the exact revision, and, for repairs, a VERIFIED Recovery Engine case (ADR-017);
  - builds run only in the Assembly Sandbox (ADR-015); Boom owns orchestration (ADR-007); agents use the metered runtime (ADR-013);
  - there is no verified authentication (ADR-012), no production secret vault and no managed credential provider. Nothing may pretend otherwise;
  - CI must never need real provider credentials, and no test may use a personal token.

## Decision

- **A delivery case** binds one Quality Guardian run (its revision hash, latest gate decision, recorded input manifest), an optional recovery case, one repository connection and one branch. It has a 22-state machine (`CREATED → VALIDATING → READY → AWAITING_APPROVAL → APPROVED → PREPARING → REPOSITORY_UPDATED → COMMITTED → PUSHED → RELEASE_PREPARED → BUILDING → ARTIFACT_READY → (AWAITING_APPROVAL → APPROVED →) DEPLOYING → DEPLOYED → VERIFYING → SUCCEEDED`, plus `FAILED`, `REJECTED`, `ROLLING_BACK`, `ROLLED_BACK`, `CANCELLED`, `NEEDS_HUMAN_REVIEW`). Transitions are compare-and-set on `(state, state_version)`, recorded in `delivery_events`, emitted on the Boom run and audited. `AWAITING_APPROVAL`/`APPROVED` serve two stages; `case.stage` says which.
- **Eligibility is deterministic** (no LLM or agent participates). By default the quality run must be completed, its input manifest must hash-verify and reproduce the revision, the profile must meet the policy minimum, and the latest gate decision must be PASS. If a recovery case is referenced, it must be VERIFIED for exactly that revision and verification run, and its approval must still be valid. The repository must be in the policy allow list. The branch must match the allowed patterns. The default or a protected branch is refused unless the policy explicitly allows it. FAIL, BLOCKED and INCOMPLETE gates block delivery; the only override is a **gate waiver**: owner/admin, a written reason (≥ 20 characters), a policy with `allow_gate_waiver`, audited when requested and when applied, and shown in every report.
- **Change transfer** computes the exact change set between the snapshot the work started from and the verified revision, compared against the target branch head as it is now:
  - only files the snapshot stored are compared, so files it excluded are never "deleted";
  - a path whose target content differs from the base is a **conflict**: delivery stops in `NEEDS_HUMAN_REVIEW` and nothing is overwritten. Unrelated target changes are preserved, because the commit is built on the target head's tree;
  - the transfer refuses unsafe paths, symlinks or submodules at or above a target path, binary content, secret-like values (even under a gate waiver), deletions without policy permission, and file and size limits;
  - the change set has a reviewable unified diff and a hash that binds the case, revision, repository, branch, mode, target head, every file operation and content hash, and the full commit message.
- **Approval binds the change-set hash** (owner/admin). Before writing, the target head and the gate decision are re-checked. If either changed, the approval is invalidated and the case goes to `NEEDS_HUMAN_REVIEW`.
- **Repository writes:**
  - a dedicated branch, `buildsphere/delivery-<id>` by default, or fast-forward of an allowed existing branch;
  - **never a force push, never a history rewrite.** Ref updates need the expected head and a parent relationship, and GitHub ref patches send `force: false`;
  - the commit is verified object by object before the push (parents, every path's git blob id, nothing else changed), and the remote head is verified after it;
  - commit messages carry `BuildSphere-Delivery`, `BuildSphere-Revision` and `BuildSphere-Quality-Run` trailers.
- **Provider-neutral interfaces** (`RepositoryProvider`, `DeploymentProvider`, `SecretProvider`):
  - a **GitHub adapter** uses the REST git data API with no redirects, bounded responses, repository endpoints only, and truncated trees refused;
  - **deterministic fake providers** are file-backed for development and tests and are refused in production (`DELIVERY_FAKE_PROVIDERS`);
  - **no live deployment provider is integrated**, and the API's capabilities route says so.
- **Credentials and secrets** are references, never values. The default secret provider is `disabled`, which fails closed. `dev_env` is non-production only and resolves only `env:BUILDSPHERE_DEV_SECRET_*`; development references can only be attached to development environments. Values are resolved at use time and never persisted, logged, reported, emitted or shown to agents. Without a provider:
  - private repositories and repository writes through GitHub are unavailable;
  - deployments that need secrets fail before anything is deployed.
- **Releases** have a deterministic identity (project, commit, revision) and a policy-driven version (`commit-<sha12>`, `YYYY.MM.DD.n`, or an explicit version matching the policy pattern; never invented). Notes are generated from the delivered change set and evidence.
- **Builds run only in the Assembly Sandbox** (network none, gVisor in production), using a BuildSphere build harness on a workspace rebuilt from the verified manifest:
  - Python only: a byte-compile check plus a deterministic source archive. **Wheels are not built**, because the curated images have no offline build backend;
  - the control plane re-verifies the archive hash and every archived file against the revision manifest, then records a provenance document (source, repository, commit, quality, recovery, builder: harness and command hashes, image digest, runtime profile, job spec hash).
- **Deployments:**
  - environments are `development`, `staging` or `production` and point at registered targets;
  - production always requires an approved release and an explicit admin approval of the exact deployment plan hash. The plan covers release, artifact hash, environment, target, secret reference names and the previous deployment;
  - the provider must report the approved artifact hash;
  - health uses the provider signal plus an optional HTTP check that is SSRF-guarded: https only, host in the target's registered allow list, every resolved address public, connection pinned to the vetted address, no redirects, bounded. No available check means `INCOMPLETE` and `NEEDS_HUMAN_REVIEW`, never success.
- **Rollback** restores the previous verified deployment in the same environment, through the provider. It is manual (admin, with a reason recorded as a rollback approval) or automatic on a failed health check under environment policy. The restored deployment's health is verified. Limitations are reported: no repository revert, no data or migration rollback, no undo of external side effects.
- **Orchestration:** `repository_delivery@1`, `release_workflow@1` and `deployment_workflow@1`. Approval steps and sandbox builds suspend without holding a worker. They are woken by the API decision or the run-finished hook; `POST /delivery/reconcile` recovers missed wake-ups. Every step write is fenced.
- **Agent:** `release_analyst@1` uses the read-only tools `delivery.get_case@1` and `delivery.read_diff@1` (`delivery.read`), is metered and must cite evidence. Its output is advisory with `approves: false`, enforced by its schema; it has no route or tool that changes anything.
- **Persistence:** migration `d1e2f3a4b5c6`, 12 additive tables, none storing a secret value.

## Consequences

- Every delivered commit, artifact and deployment is traceable through one report: source → quality → recovery → approvals → change set → commit → artifact and provenance → deployment → health.
- Nothing reaches a repository or an environment without a human decision bound to an exact hash. Production additionally needs an approved release.
- BuildSphere can deliver to GitHub only when an operator supplies a credential reference and a secret provider. In production none exists yet, so live repository writes, private repositories and secret-using deployments are honestly unavailable.
- **Deferred:**
  - a production vault or credential provider, and a GitHub App;
  - live deployment providers;
  - pull-request creation;
  - wheels and non-Python builds;
  - signed provenance (SLSA attestations);
  - binary transfer;
  - promotion workflows across environments;
  - repository-side rollback (reverts).
