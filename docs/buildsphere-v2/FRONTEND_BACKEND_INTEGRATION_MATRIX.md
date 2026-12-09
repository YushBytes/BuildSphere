# Frontend integration inventory

## Added interactions

| Component and action | Contract | Permission and persistence | Loading, success and error behavior | Verification |
| --- | --- | --- | --- | --- |
| Copilot submits a question | POST /v1/projects/{id}/copilot/turns, Question → Turn, HTTP 202 | Project member, personal turn, durable worker job, metered provider | Pending turn polled across navigation, completed answer, failed retry or cancellation | Worker/API replay, cancellation, provider-failure and source-grounding tests |
| Copilot reads history | GET /v1/projects/{id}/copilot/turns → Turn[] | Current person and project, private/no-store | Query loading/error, last 30 persisted turns | Isolation and cache-header assertions |
| Copilot cancels | POST /v1/projects/{id}/copilot/turns/{turn}/cancel → Turn | Initiating person in authorized project, engine-owned cancellation | Late answers discarded, errors shown, queued work avoids provider access | Queued and in-flight cancellation tests |
| Code and X-Ray open source | GET /repository/snapshots/{snapshot}/source, path/start_line → SourceExcerpt | Snapshot belongs to project, stored text, integrity and credential checks | 120-line window, 256 KiB limit, explicit unavailable/error states | Repository API and read-only editor browser tests |
| X-Ray compares snapshots | GET /repository/comparison, baseline/candidate/limit/offset → page and counts | Both snapshots belong to project, read-only | Paginated changes and source previews, 3D current-page representation, errors visible | Identical/add/remove/foreign-project API tests and browser selection |
| Learning review toggle | Browser preference per identity/project/analysis | Local UI preference | Review state persists across reload, independent of API analysis status | Desktop/mobile reload test |
| Journey recommends stages | Existing Intelligence, analyses, run and quality reads | Existing project authorization, no automatic mutation | Evidence labels and links, unavailable status retained | Project creation and overview browser path |

All backend calls use the existing same-origin proxy and server-side service key. The baseline route inventory below remains a reference for existing modules. Full action-level coverage for every preserved engineering route still requires reconciliation.

Static inventory of baseline page entry points and their direct typed client calls. Shared hooks, nested components and server route handlers can issue additional calls. The action-level integration and permission review remains open.

| Route | Direct client operations |
| --- | --- |
| `/activity` | `platform.organizationAudit` |
| `/approvals` | See child components and shared hooks |
| `/` | `delivery.cases`, `delivery.deployments`, `platform.organizationAudit`, `quality.runs`, `recovery.cases`, `runs.list` |
| `/projects/[projectId]/activity` | `platform.projectAudit` |
| `/projects/[projectId]/agents/[executionId]` | `agents.actions`, `agents.approvals`, `agents.decide`, `agents.execution` |
| `/projects/[projectId]/agents` | `agents.catalog`, `agents.executions` |
| `/projects/[projectId]/artifacts` | `artifacts.contentUrl`, `artifacts.list` |
| `/projects/[projectId]/bench/[runId]` | See child components and shared hooks |
| `/projects/[projectId]/bench/compare` | See child components and shared hooks |
| `/projects/[projectId]/bench` | See child components and shared hooks |
| `/projects/[projectId]/delivery/[caseId]` | `delivery.approveChangeset`, `delivery.case`, `delivery.changeset`, `delivery.events`, `delivery.report`, `delivery.reportUrl` |
| `/projects/[projectId]/delivery` | `delivery.cases`, `delivery.repositories`, `quality.runs`, `repository.snapshots` |
| `/projects/[projectId]/deployments` | `delivery.approveDeployment`, `delivery.cases`, `delivery.deployments`, `delivery.environments`, `delivery.releases`, `delivery.rollback`, `delivery.targets` |
| `/projects/[projectId]/intelligence` | `intelligence.answer`, `intelligence.approveBrief`, `intelligence.artifact`, `intelligence.briefRun`, `intelligence.clarifications`, `intelligence.dismiss`, `intelligence.idea`, `intelligence.overview`, `intelligence.putIdea`, `intelligence.srsMarkdown`, `intelligence.startBrief`, `runs.list` |
| `/projects/[projectId]` | `intelligence.overview`, `platform.archiveProject`, `platform.projectAudit`, `platform.updateProject`, `quality.runs`, `runs.list` |
| `/projects/[projectId]/quality/[runId]` | `quality.checks`, `quality.decidePlan`, `quality.findings`, `quality.gate`, `quality.plan`, `quality.reportUrl`, `quality.run`, `quality.suppress` |
| `/projects/[projectId]/quality` | `quality.profiles`, `quality.runs`, `quality.start`, `repository.snapshots` |
| `/projects/[projectId]/recovery/[caseId]` | `recovery.case`, `recovery.comparison`, `recovery.decide`, `recovery.events`, `recovery.proposal`, `recovery.requestApproval`, `recovery.rollback`, `recovery.start`, `recovery.verification` |
| `/projects/[projectId]/recovery` | `quality.findings`, `quality.runs`, `recovery.cases`, `recovery.fromQuality` |
| `/projects/[projectId]/releases` | `delivery.approveRelease`, `delivery.provenance`, `delivery.releases` |
| `/projects/[projectId]/repository` | `repository.analyses`, `repository.docs`, `repository.files`, `repository.findings`, `repository.importArchive`, `repository.importGithub`, `repository.imports`, `repository.report`, `repository.snapshot` |
| `/projects/[projectId]/sandbox/[jobId]` | `sandbox.artifacts`, `sandbox.cancel`, `sandbox.decide`, `sandbox.execution`, `sandbox.logs` |
| `/projects/[projectId]/sandbox` | `sandbox.executions`, `sandbox.workspaces` |
| `/projects/[projectId]/secrets` | `delivery.environments`, `platform.createSecret`, `platform.deleteSecret`, `platform.projectSecrets`, `platform.revokeSecret`, `platform.rotateSecret`, `platform.secretProvider` |
| `/projects/[projectId]/workflows/[runId]` | `runs.cancel`, `runs.get`, `runs.resume`, `runs.task` |
| `/projects/[projectId]/workflows` | `runs.list` |
| `/projects/[projectId]/xray` | `repository.analyses`, `repository.graph`, `repository.graphNode`, `repository.graphStats`, `repository.graphTraverse` |
| `/projects/new` | `platform.createProject` |
| `/projects` | See child components and shared hooks |
| `/readiness` | See child components and shared hooks |
| `/settings` | `delivery.capabilities`, `delivery.policies`, `delivery.repositories`, `platform.budgets`, `platform.createOrganization`, `platform.me`, `platform.members`, `platform.organizationUsage`, `platform.putBudget`, `quality.capabilities` |
| `/onboarding` | `platform.createUser`, `platform.me` |

## Review composition and presentation

| User interaction | API / storage | Evidence |
| --- | --- | --- |
| Choose review checks | Browser preference scoped to user/project | Desktop/mobile persistence check |
| Start review | POST review-runs with exact analysis, checks and idempotency key | Actual worker run and authorization tests |
| Inspect/download report | Run/task APIs and verified artifact content | Real captured review fixtures and browser acceptance |
| Present project | Loaded immutable graph, source/X-Ray links | Desktop/mobile modal, navigation and export checks |

The review builder composes supported read-only checks. Arbitrary code, custom task types and deployment actions are not accepted.

## Decision, diff and evolution integration

| Interaction | API and persistence | Acceptance |
| --- | --- | --- |
| Record/revise decision | GET/POST decisions; shared project rows, audit IDs, preserved revisions | API tenant/replay/credential tests and desktop/mobile reload/revision |
| Include project memory | use_project_memory on existing Copilot request; three current notes at worker time | Default exclusion, explicit inclusion, replay-mode mismatch tests |
| Inspect source changes | Existing source API for authorized windows; local bounded LCS presentation | Reconstruction tests, browser highlight/absent/withheld-source checks |
| Inspect relationship changes | GET repository/relationship-comparison; SQL ID differences and compatible ready analyses | Paging, reverse, version mismatch, authorization and exact revision links |
| Focus a large graph | Existing graph route extended with q/path_prefix applied before limit | Literal prefix/wildcard tests and browser requests beyond loaded-page scope |
