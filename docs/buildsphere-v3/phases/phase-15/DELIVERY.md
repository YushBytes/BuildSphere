# Phase 15 release readiness

Engineering checkpoint from `3046dc354cf394ebbc30f953a2546c78538c46f8`. Phase 14 is eligible for conditional development acceptance. The authoritative [pre-production checklist](../../PRE_PRODUCTION_RELEASE_CHECKLIST.md) remains open. Private pre-production access and configured providers were not supplied. Continue local and hosted engineering verification without a public deployment.

| Requirement | Status | Evidence or remaining requirement |
|---|---|---|
| Production configuration guards | PASS | Focused local tests exercised valid startup and rejection of unsafe production settings. This is configuration evidence. |
| Actual OIDC and session lifecycle | BLOCKED | Requires the intended HTTPS environment, issuer and server-side settings, plus real session and revocation evidence. |
| Auth0, GitHub and Google sign-in, passwordless email, recovery and abuse protection | BLOCKED | Exercise all six separately under the existing Auth0 guide. A configured provider, signed fixture or historical login record does not close these gates. |
| Private GitHub source and Vault | BLOCKED | Requires an authorized private repository and real managed credential scope, rotation and revocation. |
| gVisor isolation and operational cleanup | BLOCKED | Hosted gVisor probes are available. Repeat on the actual release host with its effective limits and cleanup configuration. |
| Intermittent PID exhaustion | BLOCKED | No new verified root cause. Preserve the original probes, diagnostics and sustained recovery gate. |
| Distributed admission, capacity and cancellation | BLOCKED | Existing local and hosted cancellation checks do not establish admission or capacity across release hosts. |
| External website and API verification | BLOCKED | Requires explicit owner-authorized targets, methods and side-effect scope. |
| AI quality, failure handling and performance | BLOCKED | Existing bounded local evidence does not establish representative release workloads or actual deployment performance. |
| Native/model redistribution | BLOCKED | Requires review of the exact artifacts to distribute, including notices and source obligations. |
| Privacy, retention, backup/restore and operational security | BLOCKED | Requires verified release retention, authorized restore, access controls and lifecycle evidence. |
| Complete authorized erasure | BLOCKED | Active-data erasure is implemented for exclusive private maintenance. Production backup expiry, restored-copy reconciliation, actual Vault/runtime cleanup and distributed operations require verification. |
| Human and product-owner verification | BLOCKED | Human accessibility, physical devices, applicable voice review and owner acceptance remain open. |

`GET /platform/projects/{project_id}/erasure-inventory` returns direct counts, dependent table names, missing direct schema tables and selected active or unclean jobs. The inventory includes Preview, Testing, Insights and Evolution tables where present, and makes workspace, cached files, managed secrets, runtime resources, audit and backups explicit. Counts contain no artifact contents, source, credentials or prompt values. The focused test verifies sibling counts are excluded and a non-owner cannot access the inventory. This endpoint is a planning surface and makes no deletion or permanence promise.

## Privacy and improvement workflows

Settings lets an organization owner select an archived project, inspect cleanup blockers, confirm the exact project ID and acknowledge audit and backup retention. Requests are persisted as tenant-scoped receipts. A receipt fences project authorization and remains readable after the project row disappears. Use the existing run controls to cancel active work before confirming erasure. The API refuses the request while known work is active or cleanup is incomplete. The readiness workspace links to privacy controls and provides a gate-specific improvement brief with evidence and revalidation criteria.

An operator must stop all API replicas and workers, confirm that in-flight work has drained, and use the owning workspace and runtime host. From the repository root run `python -m scripts.project_erasure <receipt-id> --confirm-api-and-workers-stopped` until the receipt is completed. The first successful step removes verified managed resources and project-scoped secrets, detaches the workspace to quarantine, and verifies the project-attributed rows were removed. The next step purges the quarantine and records completion. Provider outages and unverified resource ownership stop advancement. Check the last durable stage before resuming. Organization audit records and authorized backups remain subject to their own retention schedules. A restored dataset must reconcile erasure receipts before serving traffic.

## Engineering evidence

Disposable local tests verify owner confirmation, active-job refusal, the authorization fence, interrupted provider deletion and resumption across database sessions, repeat completion, and preservation of a sibling project's row, identical-content artifact and secret. The hosted Compose workflow includes real desktop confirmation and mobile receipt checks, a scoped axe audit and screenshot capture. Check the exact commit's [hosted workflow runs](https://github.com/YushBytes/BuildSphere/actions/workflows/ci.yml?query=branch%3Afeature%2Fbuildsphere-v3) for outcomes and artifacts. Live Vault, production runtime cleanup and production restore evidence remain open.

The first hosted candidate passed six jobs, including the [desktop and mobile privacy walkthrough](https://github.com/YushBytes/BuildSphere/actions/runs/50752621607/artifacts/17416334714). The hardened browser sequence received a 409 when the next scenario tried to reuse a preview. The previous scenario had already hidden the interactive image in passive mode and could close the browser context before the Stop request completed. The test now requires a successful Stop response and polls for the persisted stopped state before allowing the next scenario to reuse that project. The local platform, managed-secret and configuration verification finished with 96 passed and 2 skipped. The fresh SQLite migration and drift check also passed.
