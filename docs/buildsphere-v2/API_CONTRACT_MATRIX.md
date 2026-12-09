# Current API contract inventory

Generated from the development FastAPI application. All new project routes retain service-key and project-membership dependencies. Copilot history and cancellation additionally restrict access to the initiating person. Consult the route implementation for operations whose response schema is unspecified.

| Method | Path | Request body | Successful response |
| --- | --- | --- | --- |
| GET | `/` | — | 200 unspecified |
| GET | `/auth/config` | — | 200 object |
| POST | `/auth/logout` | — | 200 unspecified |
| POST | `/auth/oidc/callback` | LoginComplete | 200 unspecified |
| POST | `/auth/oidc/login` | LoginStart | 200 unspecified |
| GET | `/auth/sessions` | — | 200 unspecified |
| POST | `/auth/sessions/revoke-all` | — | 200 unspecified |
| DELETE | `/auth/sessions/{session_id}` | — | 200 unspecified |
| GET | `/health` | — | 200 unspecified |
| GET | `/health/live` | — | 200 unspecified |
| GET | `/health/ready` | — | 200 unspecified |
| GET | `/platform/jobs/{job_id}` | — | 200 JobRead |
| POST | `/platform/organizations` | OrganizationCreate | 201 OrganizationRead |
| GET | `/platform/organizations` | — | 200 list[OrganizationMembershipRead] |
| GET | `/platform/organizations/{organization_id}` | — | 200 OrganizationRead |
| GET | `/platform/organizations/{organization_id}/audit-logs` | — | 200 list[AuditLogRead] |
| PUT | `/platform/organizations/{organization_id}/budgets` | BudgetWrite | 200 BudgetRead |
| GET | `/platform/organizations/{organization_id}/budgets` | — | 200 list[BudgetRead] |
| GET | `/platform/organizations/{organization_id}/members` | — | 200 list[OrganizationMemberRead] |
| POST | `/platform/organizations/{organization_id}/projects` | ProjectCreate | 201 ProjectRead |
| GET | `/platform/organizations/{organization_id}/projects` | — | 200 list[ProjectRead] |
| GET | `/platform/organizations/{organization_id}/usage` | — | 200 unspecified |
| GET | `/platform/plugins` | — | 200 list[PluginRead] |
| GET | `/platform/plugins/{plugin_id}` | — | 200 PluginRead |
| GET | `/platform/projects/{project_id}` | — | 200 ProjectRead |
| PATCH | `/platform/projects/{project_id}` | ProjectUpdate | 200 ProjectRead |
| POST | `/platform/projects/{project_id}/archive` | — | 200 ProjectRead |
| GET | `/platform/projects/{project_id}/audit-logs` | — | 200 list[AuditLogRead] |
| GET | `/platform/projects/{project_id}/jobs` | — | 200 list[JobRead] |
| GET | `/platform/projects/{project_id}/plugins` | — | 200 list[ProjectPluginRead] |
| POST | `/platform/projects/{project_id}/plugins` | ProjectPluginEnable | 201 ProjectPluginRead |
| DELETE | `/platform/projects/{project_id}/plugins/{plugin_slug}` | — | 204 — |
| GET | `/platform/projects/{project_id}/runs` | — | 200 list[src__boom__schemas__run__RunRead] |
| GET | `/platform/projects/{project_id}/runs/{run_id}` | — | 200 src__boom__schemas__run__RunRead |
| GET | `/platform/projects/{project_id}/runs/{run_id}/events` | — | 200 unspecified |
| GET | `/platform/readiness` | — | 200 unspecified |
| POST | `/platform/users` | UserCreate | 201 UserRead |
| GET | `/platform/users/me` | — | 200 UserRead |
| GET | `/v1/agents` | — | 200 unspecified |
| GET | `/v1/agents/{agent_id}` | — | 200 unspecified |
| GET | `/v1/bench/suites` | — | 200 unspecified |
| GET | `/v1/bench/suites/{key}/{version}` | — | 200 unspecified |
| GET | `/v1/bench/suites/{key}/{version}/tasks` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/agent-approvals` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/agent-approvals/{approval_id}/decision` | DecisionRequest | 200 unspecified |
| POST | `/v1/projects/{project_id}/agent-executions` | ExecutionRequest | 202 unspecified |
| GET | `/v1/projects/{project_id}/agent-executions` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/agent-executions/{execution_id}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/agent-executions/{execution_id}/actions` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/agent-executions/{execution_id}/approvals` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/artifacts` | — | 200 ArtifactPage |
| GET | `/v1/projects/{project_id}/artifacts/{artifact_id}` | — | 200 src__platform__artifacts__api__ArtifactRead |
| GET | `/v1/projects/{project_id}/artifacts/{artifact_id}/content` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/compare` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/overview` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/regressions` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/bench/runs` | RunCreate | 202 unspecified |
| GET | `/v1/projects/{project_id}/bench/runs` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/runs/{run_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/bench/runs/{run_id}/cancel` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/runs/{run_id}/report` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/bench/runs/{run_id}/results` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/copilot/turns` | — | 200 list[Turn] |
| POST | `/v1/projects/{project_id}/copilot/turns` | Question | 202 Turn |
| POST | `/v1/projects/{project_id}/copilot/turns/{turn_id}/cancel` | — | 200 Turn |
| GET | `/v1/projects/{project_id}/delivery/capabilities` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases` | CaseCreate | 202 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases/{case_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases/{case_id}/approval` | ChangesetDecision | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases/{case_id}/cancel` | CancelRequest or null | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases/{case_id}/changeset` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases/{case_id}/deployments` | DeploymentCreate | 202 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases/{case_id}/events` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases/{case_id}/releases` | ReleaseCreate | 202 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases/{case_id}/report` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/cases/{case_id}/reports` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/cases/{case_id}/revalidate` | — | 202 unspecified |
| GET | `/v1/projects/{project_id}/delivery/deployments` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/deployments/{deployment_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/deployments/{deployment_id}/approval` | DeploymentDecision | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/deployments/{deployment_id}/health` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/deployments/{deployment_id}/rollback` | src__workflows__delivery_api__RollbackRequest | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/environments` | EnvironmentCreate | 201 unspecified |
| GET | `/v1/projects/{project_id}/delivery/environments` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/history` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/policies` | — | 200 unspecified |
| PUT | `/v1/projects/{project_id}/delivery/policies` | PolicyDocument | 201 unspecified |
| POST | `/v1/projects/{project_id}/delivery/reconcile` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/releases` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/releases/{release_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/releases/{release_id}/approval` | ReleaseDecision | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/releases/{release_id}/artifact` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/releases/{release_id}/provenance` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/repositories` | RepositoryCreate | 201 unspecified |
| GET | `/v1/projects/{project_id}/delivery/repositories` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/repositories/{repository_id}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/delivery/repositories/{repository_id}/branches` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/repositories/{repository_id}/revoke` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/delivery/secret-refs` | SecretRefCreate | 201 unspecified |
| GET | `/v1/projects/{project_id}/delivery/secret-refs` | — | 200 unspecified |
| DELETE | `/v1/projects/{project_id}/delivery/secret-refs/{ref_id}` | — | 204 — |
| POST | `/v1/projects/{project_id}/delivery/targets` | TargetCreate | 201 unspecified |
| GET | `/v1/projects/{project_id}/delivery/targets` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/intelligence` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/intelligence/artifacts/{kind}` | — | 200 src__intelligence__api__ArtifactRead |
| GET | `/v1/projects/{project_id}/intelligence/artifacts/{kind}/versions` | — | 200 Page_ArtifactSummary_ |
| GET | `/v1/projects/{project_id}/intelligence/artifacts/{kind}/versions/{version}` | — | 200 src__intelligence__api__ArtifactRead |
| POST | `/v1/projects/{project_id}/intelligence/brief-runs` | — | 202 BriefRunRead |
| GET | `/v1/projects/{project_id}/intelligence/brief-runs/{run_id}` | — | 200 BriefRunRead |
| POST | `/v1/projects/{project_id}/intelligence/brief-runs/{run_id}/approval` | ApprovalRequest | 200 BriefRunRead |
| GET | `/v1/projects/{project_id}/intelligence/clarifications` | — | 200 list[ClarificationRead] |
| POST | `/v1/projects/{project_id}/intelligence/clarifications/answers` | ClarificationAnswersRequest | 200 list[ClarificationRead] |
| POST | `/v1/projects/{project_id}/intelligence/clarifications/{question_id}/dismiss` | DismissRequest | 200 ClarificationRead |
| PUT | `/v1/projects/{project_id}/intelligence/idea` | IdeaInput | 200 IdeaRevisionRead |
| GET | `/v1/projects/{project_id}/intelligence/idea` | — | 200 IdeaRevisionRead |
| GET | `/v1/projects/{project_id}/intelligence/idea/revisions` | — | 200 Page_IdeaRevisionRead_ |
| PUT | `/v1/projects/{project_id}/intelligence/requirements` | RequirementSet | 201 src__intelligence__api__ArtifactRead |
| GET | `/v1/projects/{project_id}/intelligence/specification` | — | 200 ProjectSpecification |
| POST | `/v1/projects/{project_id}/intelligence/specification/snapshots` | — | 201 src__intelligence__api__ArtifactRead |
| POST | `/v1/projects/{project_id}/intelligence/specification/snapshots/{version}/decision` | SpecificationDecisionRequest | 201 SpecificationDecisionRead |
| GET | `/v1/projects/{project_id}/intelligence/specification/snapshots/{version}/decision` | — | 200 SpecificationDecisionRead |
| GET | `/v1/projects/{project_id}/intelligence/srs/versions/{version}/markdown` | — | 200 string |
| POST | `/v1/projects/{project_id}/planning-runs` | PlanningRunRequest | 202 src__boom__engine__api__RunRead |
| GET | `/v1/projects/{project_id}/quality/capabilities` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/compare` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/findings/{fingerprint}` | — | 200 unspecified |
| PUT | `/v1/projects/{project_id}/quality/findings/{fingerprint}/suppression` | SuppressionRequest | 200 unspecified |
| DELETE | `/v1/projects/{project_id}/quality/findings/{fingerprint}/suppression` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/policies/{kind}` | — | 200 unspecified |
| PUT | `/v1/projects/{project_id}/quality/policies/{kind}` | PolicyDocument | 201 unspecified |
| GET | `/v1/projects/{project_id}/quality/profiles` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/quality/reconcile` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/quality/runs` | QualityRunRequest | 202 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/quality/runs/{run_id}/approval` | PlanDecision | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/architecture` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/quality/runs/{run_id}/cancel` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/checks` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/dependencies` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/evidence` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/findings` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/gate` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/quality/runs/{run_id}/gate/evaluate` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/plan` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/report` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/secrets` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/quality/runs/{run_id}/tests` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases` | ManualCase | 202 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/from-quality` | CaseFromQuality | 202 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/cancel` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/comparison` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/diagnosis` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/events` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/files` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/proposals` | — | 202 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/proposals` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/proposals/{proposal_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/proposals/{proposal_id}/approval` | src__workflows__recovery_api__ApprovalDecision | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/proposals/{proposal_id}/request-approval` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/report` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/rollback` | src__workflows__recovery_api__RollbackRequest | 200 unspecified |
| POST | `/v1/projects/{project_id}/recovery/cases/{case_id}/start` | — | 202 unspecified |
| GET | `/v1/projects/{project_id}/recovery/cases/{case_id}/verification` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/history` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/recovery/policies` | — | 200 unspecified |
| PUT | `/v1/projects/{project_id}/recovery/policies` | PolicyDocument | 201 unspecified |
| POST | `/v1/projects/{project_id}/recovery/reconcile` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/docs` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/docs/{name}` | — | 200 string |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/findings` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/graph` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/graph/nodes/{node_id}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/graph/search` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/graph/stats` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/graph/traverse` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/analyses/{analysis_id}/reports/{kind}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/comparison` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/imports` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/repository/imports/archive` | — | 202 unspecified |
| POST | `/v1/projects/{project_id}/repository/imports/github` | GitHubImport | 202 unspecified |
| POST | `/v1/projects/{project_id}/repository/imports/private` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/imports/{run_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/repository/imports/{run_id}/cancel` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/snapshots` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/snapshots/{snapshot_id}` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/snapshots/{snapshot_id}/analyses` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/snapshots/{snapshot_id}/files` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/repository/snapshots/{snapshot_id}/source` | — | 200 SourceExcerpt |
| GET | `/v1/projects/{project_id}/runs` | — | 200 RunPage |
| GET | `/v1/projects/{project_id}/runs/{run_id}` | — | 200 RunDetail |
| POST | `/v1/projects/{project_id}/runs/{run_id}/cancel` | — | 200 src__boom__engine__api__RunRead |
| GET | `/v1/projects/{project_id}/runs/{run_id}/events` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/runs/{run_id}/resume` | — | 200 src__boom__engine__api__RunRead |
| GET | `/v1/projects/{project_id}/runs/{run_id}/tasks/{task_id}` | — | 200 TaskDetail |
| POST | `/v1/projects/{project_id}/sandbox/executions` | ExecutionCreate | 202 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/executions` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/executions/{job_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/sandbox/executions/{job_id}/approval` | src__workflows__sandbox_api__ApprovalDecision | 200 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/executions/{job_id}/artifacts` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/sandbox/executions/{job_id}/cancel` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/executions/{job_id}/logs` | — | 200 string |
| POST | `/v1/projects/{project_id}/sandbox/reconcile` | — | 202 unspecified |
| POST | `/v1/projects/{project_id}/sandbox/workspaces` | WorkspaceCreate | 201 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/workspaces` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/workspaces/{workspace_id}` | — | 200 unspecified |
| POST | `/v1/projects/{project_id}/sandbox/workspaces/{workspace_id}/cleanup` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/sandbox/workspaces/{workspace_id}/files` | — | 200 unspecified |
| GET | `/v1/projects/{project_id}/secrets` | — | 200 object |
| POST | `/v1/projects/{project_id}/secrets` | SecretCreate | 201 unspecified |
| DELETE | `/v1/projects/{project_id}/secrets/{secret_id}` | — | 204 — |
| POST | `/v1/projects/{project_id}/secrets/{secret_id}/revoke` | SecretRevoke | 200 unspecified |
| POST | `/v1/projects/{project_id}/secrets/{secret_id}/rotate` | SecretRotate | 200 unspecified |
| GET | `/v1/projects/{project_id}/usage` | — | 200 ProjectUsage |
| GET | `/v1/secrets/provider` | — | 200 object |

## Bounded review composition

| Method | Path | Request body | Successful response |
| --- | --- | --- | --- |
| POST | `/v1/projects/{project_id}/review-runs` | ReviewInput | 202 RunRead (200 on idempotent replay) |

The worker re-authorizes the initiating person and binds the report to a completed project analysis. Only inventory, structure and static-risk checks are accepted. Selected checks, task states and report artifacts persist through the existing workflow engine.

Copilot submission also accepts use_history (default true). DELETE /v1/projects/{project_id}/copilot/turns removes only the initiating person's settled turns and refuses pending responses. Reusing an erased turn ID is rejected against the retained workflow idempotency record. History exposes safe failure codes through one batched run lookup.

## Private response streaming

| Method | Path | Request body | Successful response |
| --- | --- | --- | --- |
| GET | `/v1/projects/{project_id}/copilot/turns/{turn_id}/events` | — | 200 private SSE snapshots |

The stream requires personal turn ownership. A fresh query enforces active identity and current membership for each snapshot. Sessions end after 15 seconds and reconnect without generating provider work. The response is private and not cacheable. The browser follows one latest pending response per Copilot view and keeps bounded polling fallback.

## Shared decision memory and graph evolution

| Method | Path | Contract |
| --- | --- | --- |
| GET | `/v1/projects/{project_id}/decisions` | Private/no-store DecisionPage; limit 1–50, bounded offset |
| POST | `/v1/projects/{project_id}/decisions` | UUID idempotency, title/decision/rationale bounds, optional authorized analysis and one-successor revision |
| GET | `/v1/projects/{project_id}/repository/relationship-comparison` | Authorized snapshots, ready compatible analyses, paged extracted non-containment edge changes |

Copilot accepts use_project_memory (default false). Only three current project notes enter opted-in worker context; saved turn metadata retains IDs. Graph reads accept q and a literal path_prefix before the result limit. Existing source credential/integrity checks and approval boundaries remain in force.

Architecture UI uses the existing graph node_kinds contract for component,endpoint,table,dependency before bounds; selected-file symbols use literal path_prefix. General node/edge filter choices use existing node_kinds/edge_kinds parameters. No new route or authorization exception is introduced by this correction.
