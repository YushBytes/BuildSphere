# Frontend integration inventory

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
