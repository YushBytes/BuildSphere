# Phase 11: Integration audit

This audit covers the hand-offs between the systems built in Phases 1–10. It was written from the source code, the
live OpenAPI schema (164 paths, 186 operations) and tests run against the composed backend, not from earlier phase
reports. Each finding names its evidence and its resolution.

## Method

1. Each hand-off was traced in the source: which identifier one system passes to the next, which hash it binds, and
   who re-verifies it.
2. Every system was composed into one Boom registry (`tests/integration/conftest.py`). The whole lifecycle was then
   driven through the public API with real workers and a real database. Only the LLM, sandbox runtime and delivery
   providers are deterministic fakes, and each is labelled.
3. The live OpenAPI schema was used to generate a cross-tenant matrix over every project-scoped route.
4. The frontend's assumptions were compared with backend responses captured from the real backend, then checked live
   in a real browser against a real API.

## Hand-offs verified

| From → to | What is handed over | Binding and re-verification | Evidence |
|---|---|---|---|
| Intelligence → planning | Approved Engineering Brief snapshot (version) | `engineering_plan` refuses unapproved snapshots; the run records `spec_snapshot_sha256`; the plan artifact records `plan_sha256` | `test_canonical_lifecycle` step 7 |
| Project Intelligence → Quality | Snapshot id (manifest hash) | The quality run's input manifest records the snapshot; `revision_sha256` is recomputed | lifecycle steps 8–16 |
| Quality → Recovery | Quality run id and finding ids | The case's base revision must equal the run's `revision_sha256`; diagnosis observations cite the finding id | lifecycle steps 17–18 |
| Recovery → Sandbox | Approved proposal | Sandbox jobs carry `approval_source=recovery:<case>:<proposal hash prefix>`; the patch harness re-checks the proposal hash | lifecycle; sandbox job traceability assertion |
| Recovery → Quality (verification) | Repaired revision | The independent quality run records `approval_source=recovery:…` and must reach PASS on `expected_revision_sha256` | lifecycle step 22 |
| Quality / Recovery → Delivery | Verification quality run plus recovery case | Eligibility needs gate PASS, a VERIFIED case, the policy's quality profile and a valid input manifest | lifecycle step 23; `test_missing_evidence_and_an_insufficient_profile_block_delivery`; `test_a_tampered_change_set_or_verified_input_fails_closed` |
| Delivery → repository provider | Change set (hash approved) | The commit's content and parent are verified in the (fake) repository; the default branch is untouched | lifecycle step 24; `test_a_missed_wakeup_is_recovered_by_reconciliation` |
| Delivery → Sandbox → release | Revision to build | The artifact hash is recomputed before release approval and before deployment | lifecycle steps 25–26; `test_a_tampered_release_artifact_is_never_deployed` |
| Release → deployment | Artifact hash plus plan hash | Production needs a plan approval with the exact plan hash; health is required | lifecycle steps 27–29 |
| Agents → any system | Read-only tools; proposals only | `approves: false`; usage metered; an LLM failure leaves domain state untouched | lifecycle step 11; `test_unavailable_providers_and_llm_failures_never_succeed` |

## Findings and resolutions

| # | Finding | Severity | Resolution |
|---|---|---|---|
| 1 | **The generic run controls bypassed the domain systems.** `POST /runs/{id}/cancel` and `/resume` acted on any Boom run, including runs owned by Sandbox, Quality, Recovery and Delivery. Cancelling a release build this way changed the Boom run without updating the release, case, sandbox job or pending approvals, and skipped the owning system's role checks (Delivery cancellation is admin-only). | High | Workflows now declare an owner (`Registry.set_workflow_owner`). The generic endpoints answer `409 managed_by_domain` and name the owner. `RunRead.managed_by` exposes ownership. The UI hides the generic controls and links to the owning system. Generic runs (briefs, plans, imports, agents) keep the generic controls. Tests: `test_generic_run_controls_cannot_bypass_domain_systems`, lifecycle `managed_by` assertions. |
| 2 | **Agent tool approvals could not be listed per project.** Approvals were only reachable per execution, so the Approval Center polled executions and filtered on a status that never occurs (finding 3). Pending agent approvals were never shown. | Medium | New read-only `GET /v1/projects/{id}/agent-approvals?status=`. Decisions still go only through `POST /agent-approvals/{id}/decision`, with the same authorization and exact operation-hash binding; no generic approval endpoint was added. Tests: `test_agents_api.py` (planner approval), isolation matrix, Approval Center integration test. |
| 3 | **Frontend agent status mismatch.** The frontend expected agent executions to report `waiting_approval`; the API reports `awaiting_approval`. The execution page stopped polling while an approval was pending. (Boom runs and tasks really do use `waiting_approval`; those checks were correct.) | Medium | The execution page and Approval Center now use the correct status and the new list. |
| 4 | **The engineering plan was unreachable from the UI.** `engineering_plan@1` existed in the backend, but nothing in the frontend started it or showed its result. | Medium | Engineering-plan panel on the Intelligence page: starts from the approved snapshot version and shows run status, snapshot hash, plan hash and the stored plan artifact. |
| 5 | **Wrong permission text.** The Approval Center said a project member could approve a brief; the backend requires owner/admin (`get_admin_project`). Agent tool approvals were described the same way. | Low | Text corrected to "Owner/admin". |
| 6 | **A rejected identity was silently retried.** When the API rejected the identity (unknown user, other backend), every page showed its own 401 error and nothing sent the person back to choose an identity. | Low | 401s from any query or mutation raise one application event. The shell redirects to `/onboarding?reason=identity`, which explains what happened. Tests: shell integration test, live e2e. |
| 7 | **A deployment integrity failure crashed the task.** `DeployHandler` checked the approval and the artifact hash before moving the case to `DEPLOYING`. A failure then attempted the illegal transition `ARTIFACT_READY → FAILED`, raised, and left the deployment stuck in `approved`. Nothing was deployed, but the failure was not recorded. | High | The attempt is recorded first (`DEPLOYING`), then every refusal is a legal `DEPLOYING → FAILED` with `status_detail.code`. The provider is called only after every check passes. Test: `test_a_tampered_release_artifact_is_never_deployed` (asserts `ARTIFACT_INTEGRITY_FAILED` and that the provider was never called). |
| 8 | **Choosing an identity intermittently bounced back to onboarding.** `selectUser` called `QueryClient.clear()`, which removed the session query that the long-lived `SessionProvider` observer was attached to. The observer kept the removed query with `userId: null`, so the shell redirected to onboarding. Only the live browser test exposed this; jsdom never triggered it. | High (blocks first use) | Identity switches drop every other cached query, cancel in-flight requests and clear mutations, but keep the session query. Live e2e onboarding failed 2 of 3 times before the fix and passes after. |
| 9 | **Proxied API content had no content policy.** Downloads were attachments, but the proxy set no CSP on API responses. | Low (defence in depth) | `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; sandbox` and `nosniff` on every proxied response. |
| 10 | **No guard against server secrets in the client bundle.** | Low | `npm run scan:bundle` after every production build in CI, with a canary key present at build time. It checks for server environment reads, the API-key header, the configured key value and credential patterns. Verified to catch a planted leak. |

## Confirmed as designed (no change)

- **Member-level cancellation.** Members may cancel quality runs, sandbox jobs, imports and recovery cases. This stops
  work and invalidates pending approvals but grants nothing. Delivery cancellation is admin-only. Role restriction of
  run controls remains an open item (PHASE_STATUS).
- **Repository analysis is not owned.** Its runs are resumable through the generic endpoint by design: a failed step
  resumes without recomputing earlier steps.
- **Agent approvals stay per system.** Every approval is decided by the system that owns it, with its own role check
  and hash binding. There is no cross-system approval endpoint.
- **Fake providers are labelled at every layer:** capabilities (`available`, `live_*` lists), reports
  ("NOT a live repository/deployment"), and UI badges.

## Not resolved in this phase

| Item | Why |
|---|---|
| Production authentication | No vendor selected (ADR-012). The development identity remains development-only and is refused by production builds unless explicitly overridden. |
| Live repository and deployment providers, secrets vault | Phase 9 limits (ADR-018). Lifecycle tests use labelled fakes. |
| Role restriction of generic run controls for unowned runs | Unchanged; tracked in PHASE_STATUS. |
