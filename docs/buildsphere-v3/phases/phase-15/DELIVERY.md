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
| Complete authorized erasure | FAIL | Owner-only inventory implemented. The destructive workflow, write fencing, quiescence, managed secret cleanup, interruption recovery and backup-expiry verification are outstanding. |
| Human and product-owner verification | BLOCKED | Human accessibility, physical devices, applicable voice review and owner acceptance remain open. |

`GET /platform/projects/{project_id}/erasure-inventory` returns direct counts, dependent table names, missing direct schema tables and selected active or unclean jobs. The inventory includes Preview, Testing, Insights and Evolution tables where present, and makes workspace, cached files, managed secrets, runtime resources, audit and backups explicit. Counts contain no artifact contents, source, credentials or prompt values. The focused test verifies sibling counts are excluded and a non-owner cannot access the inventory. This endpoint is a planning surface and makes no deletion or permanence promise.

The existing readiness surface now presents mandatory release gates independently of deployment configuration observations. No release is certified. Privacy controls, durable erasure progress UI, improvement lifecycle integration, visual evidence and final hosted verification are pending.

The workspace erasure primitive now detaches a single UUID-scoped project directory into a same-filesystem quarantine and supports retrying removal after interruption. It rejects ambiguous paths, a reappearing workspace and mounted filesystems detected in the Linux quarantine. A disposable test verifies sibling data survives, including an identical-content blob. The primitive requires exclusive ownership and a write fence. It is not exposed as a project-deletion endpoint while those controls and the persistent database and provider workflow are pending.
