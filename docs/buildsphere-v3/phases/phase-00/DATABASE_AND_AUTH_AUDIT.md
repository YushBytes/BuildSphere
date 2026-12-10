# Database, ownership and authentication audit

SQLAlchemy 2.0.36 and Alembic 1.14.0 are pinned. Existing migration history includes 18 revisions; disposable runtime SQLite upgraded to head `a123456789bc`. PostgreSQL remains the intended production engine; SQLite uses explicit foreign-key enforcement and temporary test databases. No existing user database was migrated or read for this audit.

`platform_projects.organization_id` is a non-null FK with organization/slug uniqueness. Users, organizations and memberships establish current access, not direct V3 account ownership. `RepositorySnapshot` stores project/organization IDs, resolved commit or archive hashes and immutable manifest identity. File contents are scoped blobs; analysis cache keys bind snapshot/analyzer version. Quality, recovery, delivery, agents and jobs retain their own evidence/run records. `src/platform/models/project.py` soft-archives projects, which is not a complete source/evidence deletion implementation.

Identity: `dev_header` trusts an unverified X-User-Id and is refused by production configuration. `oidc` verifies provider tokens through `src/platform/auth/oidc.py`, then issues opaque sessions whose hashes are stored. Frontend httpOnly cookies and server-side proxy avoid exposing service keys or bearer sessions to page code. Real issuer/client registration, social providers, passwordless email delivery and account linking are unverified or future work. Separate repository authorization from login; private import still returns 501 even though generic Vault and GitHub App adapter code exists elsewhere.

## Proposed ownership and evidence migration — not implemented

1. Approve owner/compatibility design, schema versioning, deletion and retention rules. Back up and verify restore before a future migration.
2. Add account-owner mapping with deterministic handling of existing multi-member organizations. Do not silently assign shared projects to one person or erase memberships.
3. Keep internal tenant identifiers and existing authorization paths during compatibility. Resolve one shared project/version context on every request and job.
4. Add immutable version-aware evidence/finding/job envelopes and map legacy IDs, content hashes and source spans without changing historical records.
5. Backfill in a disposable copy, compare row/blob ownership and counts, check orphans, unique constraints and cross-account access. Exercise both SQLite and PostgreSQL.
6. Switch UI/library only after verified mapping; preserve old readers through a compatibility window. Disable legacy mutation routes only under future phase authorization.
7. Rehearse rollback from backup and dual-readable schema before production. Do not rely on downgrades that drop new evidence to preserve user work.

Acceptance: owner-only APIs, foreign-version rejection, shared-project ambiguity review, concurrent import idempotency, session expiry/revocation, cascading deletion/retention, blob integrity and job resume. Conceptual V3 entities are described in [technical architecture](../../TECHNICAL_ARCHITECTURE.md), not mandated as one table each.

## Actual mapped table declarations

Table presence is static evidence, not a live data inventory or schema drift proof.

| Model | Table | Evidence |
|---|---|---|
| AgentExecution | `agent_executions` | `src/agents/models.py:19` |
| AgentAction | `agent_actions` | `src/agents/models.py:51` |
| AgentApproval | `agent_approvals` | `src/agents/models.py:76` |
| BenchSuite | `bench_suites` | `src/bench/models.py:23` |
| BenchTask | `bench_tasks` | `src/bench/models.py:42` |
| BenchRun | `bench_runs` | `src/bench/models.py:59` |
| BenchResult | `bench_results` | `src/bench/models.py:94` |
| DeliveryRepository | `delivery_repositories` | `src/delivery/models.py:30` |
| DeliveryCase | `delivery_cases` | `src/delivery/models.py:48` |
| DeliveryEvent | `delivery_events` | `src/delivery/models.py:86` |
| DeliveryApproval | `delivery_approvals` | `src/delivery/models.py:101` |
| DeliveryRelease | `delivery_releases` | `src/delivery/models.py:119` |
| DeliveryTarget | `delivery_targets` | `src/delivery/models.py:149` |
| DeliveryEnvironment | `delivery_environments` | `src/delivery/models.py:164` |
| DeliverySecretRef | `delivery_secret_refs` | `src/delivery/models.py:180` |
| DeliveryDeployment | `delivery_deployments` | `src/delivery/models.py:196` |
| DeliveryLink | `delivery_links` | `src/delivery/models.py:223` |
| DeliveryReport | `delivery_reports` | `src/delivery/models.py:237` |
| DeliveryPolicyRecord | `delivery_policies` | `src/delivery/models.py:251` |
| CopilotTurn | `copilot_turns` | `src/intelligence/models.py:30` |
| ProjectDecision | `project_decisions` | `src/intelligence/models.py:44` |
| IdeaRevision | `intelligence_idea_revisions` | `src/intelligence/models.py:63` |
| IntelligenceArtifact | `intelligence_artifacts` | `src/intelligence/models.py:76` |
| ClarificationQuestion | `intelligence_clarification_questions` | `src/intelligence/models.py:103` |
| ClarificationAnswer | `intelligence_clarification_answers` | `src/intelligence/models.py:140` |
| SpecificationApproval | `intelligence_specification_approvals` | `src/intelligence/models.py:156` |
| WorkerHeartbeat | `platform_worker_heartbeats` | `src/platform/health.py:15` |
| RateLimitWindow | `platform_rate_limits` | `src/platform/ratelimit.py:35` |
| RepositorySnapshot | `pi_snapshots` | `src/project_intel/models.py:22` |
| SnapshotFile | `pi_files` | `src/project_intel/models.py:51` |
| ProjectAnalysis | `pi_analyses` | `src/project_intel/models.py:68` |
| GraphNode | `pi_nodes` | `src/project_intel/models.py:86` |
| GraphEdge | `pi_edges` | `src/project_intel/models.py:104` |
| Finding | `pi_findings` | `src/project_intel/models.py:121` |
| QualityRun | `quality_runs` | `src/quality/models.py:31` |
| QualityCheck | `quality_checks` | `src/quality/models.py:76` |
| QualityFinding | `quality_findings` | `src/quality/models.py:101` |
| QualityFindingState | `quality_finding_states` | `src/quality/models.py:134` |
| QualityEvidence | `quality_evidence` | `src/quality/models.py:153` |
| QualityGateDecision | `quality_gate_decisions` | `src/quality/models.py:169` |
| QualityReport | `quality_reports` | `src/quality/models.py:184` |
| QualityPolicy | `quality_policies` | `src/quality/models.py:198` |
| RecoveryCase | `recovery_cases` | `src/recovery/models.py:25` |
| RecoveryCaseEvent | `recovery_case_events` | `src/recovery/models.py:62` |
| RecoveryProposal | `recovery_proposals` | `src/recovery/models.py:77` |
| RecoveryApproval | `recovery_approvals` | `src/recovery/models.py:102` |
| RecoveryAttempt | `recovery_attempts` | `src/recovery/models.py:120` |
| RecoveryLink | `recovery_links` | `src/recovery/models.py:144` |
| RecoveryReport | `recovery_reports` | `src/recovery/models.py:158` |
| RecoveryPolicyRecord | `recovery_policies` | `src/recovery/models.py:173` |
| SandboxWorkspace | `sandbox_workspaces` | `src/sandbox/models.py:62` |
| SandboxWorkspaceFile | `sandbox_workspace_files` | `src/sandbox/models.py:82` |
| SandboxJob | `sandbox_jobs` | `src/sandbox/models.py:93` |
| SandboxSlot | `sandbox_slots` | `src/sandbox/models.py:141` |
| WorkflowRun | `boom_workflow_runs` | `src/boom/engine/models.py:34` |
| Task | `boom_tasks` | `src/boom/engine/models.py:68` |
| TaskDependency | `boom_task_dependencies` | `src/boom/engine/models.py:111` |
| TaskAttempt | `boom_task_attempts` | `src/boom/engine/models.py:121` |
| WorkflowEvent | `boom_workflow_events` | `src/boom/engine/models.py:139` |
| BoomEvent | `boom_events` | `src/boom/models/event.py:18` |
| BoomRun | `boom_runs` | `src/boom/models/run.py:15` |
| BoomStage | `boom_stages` | `src/boom/models/stage.py:13` |
| Artifact | `artifacts` | `src/platform/artifacts/models.py:16` |
| AuthIdentity | `auth_identities` | `src/platform/auth/models.py:21` |
| AuthLoginState | `auth_login_states` | `src/platform/auth/models.py:34` |
| AuthSession | `auth_sessions` | `src/platform/auth/models.py:47` |
| AuditLog | `platform_audit_logs` | `src/platform/models/audit_log.py:12` |
| Credential | `platform_credentials` | `src/platform/models/credential.py:11` |
| Job | `platform_jobs` | `src/platform/models/job.py:12` |
| OrganizationMembership | `platform_organization_memberships` | `src/platform/models/membership.py:11` |
| Organization | `platform_organizations` | `src/platform/models/organization.py:10` |
| Plugin | `platform_plugins` | `src/platform/models/plugin.py:11` |
| Project | `platform_projects` | `src/platform/models/project.py:12` |
| ProjectPlugin | `platform_project_plugins` | `src/platform/models/project_plugin.py:9` |
| User | `platform_users` | `src/platform/models/user.py:11` |
| PlatformSecret | `platform_secrets` | `src/platform/secrets/models.py:21` |
| PlatformSecretVersion | `platform_secret_versions` | `src/platform/secrets/models.py:47` |
| UsageBudget | `usage_budgets` | `src/platform/usage/models.py:26` |
| UsageLedgerEntry | `usage_ledger` | `src/platform/usage/models.py:48` |
