/**
 * Every BuildSphere API call the UI makes, in one place (Phase 10). Each function maps to a route that exists in the
 * backend's OpenAPI schema; there are no invented endpoints. Mutations return the backend's response unchanged; the
 * UI never assumes success before the backend confirms it.
 */
import { type Page, query, request } from "./client";
import type * as T from "./types";

const v1 = (projectId: string) => `v1/projects/${projectId}`;

export const copilot = {
  clear: (p:string) => request<void>(`${v1(p)}/copilot/turns`,{method:"DELETE"}),
  cancel: (p: string, id: string) => request<T.CopilotTurn>(`${v1(p)}/copilot/turns/${id}/cancel`, {method:"POST"}),
  history: (p: string, signal?: AbortSignal) => request<T.CopilotTurn[]>(`${v1(p)}/copilot/turns`, { signal }),
  ask: (p: string, body: { request_id: string; question: string; page: string; analysis_id?: string; node_id?: string; use_history?:boolean; use_project_memory?:boolean }) =>
    request<T.CopilotTurn>(`${v1(p)}/copilot/turns`, { method: "POST", body }),
};

export const decisions = {
  list:(p:string,offset=0,signal?:AbortSignal) => request<Page<T.ProjectDecision>>(`${v1(p)}/decisions${query({offset,limit:20})}`,{signal}),
  record:(p:string,body:{request_id:string;title:string;decision:string;rationale:string;supersedes_id?:string;analysis_id?:string}) => request<T.ProjectDecision>(`${v1(p)}/decisions`,{method:"POST",body}),
};

export const platform = {
  me: (signal?: AbortSignal) => request<T.User>("platform/users/me", { signal }),
  createUser: (body: { email: string; name: string }) => request<T.User>("platform/users", { method: "POST", body }),
  organizations: (signal?: AbortSignal) => request<T.Membership[]>("platform/organizations", { signal }),
  createOrganization: (body: { name: string }) => request<T.Organization>("platform/organizations", { method: "POST", body }),
  members: (orgId: string, signal?: AbortSignal) => request<T.Member[]>(`platform/organizations/${orgId}/members`, { signal }),
  projects: (orgId: string, includeArchived = false, signal?: AbortSignal) =>
    request<T.Project[]>(`platform/organizations/${orgId}/projects${query({ include_archived: includeArchived, limit: 100 })}`, { signal }),
  createProject: (orgId: string, body: { name: string; description?: string | null }) =>
    request<T.Project>(`platform/organizations/${orgId}/projects`, { method: "POST", body }),
  project: (projectId: string, signal?: AbortSignal) => request<T.Project>(`platform/projects/${projectId}`, { signal }),
  updateProject: (projectId: string, body: { name?: string; description?: string | null; status?: string }) =>
    request<T.Project>(`platform/projects/${projectId}`, { method: "PATCH", body }),
  archiveProject: (projectId: string) => request<T.Project>(`platform/projects/${projectId}/archive`, { method: "POST" }),
  projectAudit: (projectId: string, signal?: AbortSignal) => request<T.AuditLog[]>(`platform/projects/${projectId}/audit-logs`, { signal }),
  organizationAudit: (orgId: string, signal?: AbortSignal) => request<T.AuditLog[]>(`platform/organizations/${orgId}/audit-logs`, { signal }),
  budgets: (orgId: string, signal?: AbortSignal) => request<T.Budget[]>(`platform/organizations/${orgId}/budgets`, { signal }),
  putBudget: (orgId: string, body: T.BudgetWrite) => request<T.Budget>(`platform/organizations/${orgId}/budgets`, { method: "PUT", body }),
  organizationUsage: (orgId: string, signal?: AbortSignal) => request<T.OrganizationUsage>(`platform/organizations/${orgId}/usage`, { signal }),
  usage: (projectId: string, signal?: AbortSignal) => request<T.ProjectUsage>(`${v1(projectId)}/usage`, { signal }),
  secretProvider: (signal?: AbortSignal) => request<T.SecretProvider>("v1/secrets/provider", { signal }),
  projectSecrets: (projectId: string, signal?: AbortSignal) => request<{ items: T.ProjectSecret[] }>(`${v1(projectId)}/secrets`, { signal }),
  createSecret: (projectId: string, body: { name: string; purpose: T.ProjectSecret["purpose"]; value: string; environment_id?: string | null }) =>
    request<T.ProjectSecret>(`${v1(projectId)}/secrets`, { method: "POST", body }),
  rotateSecret: (projectId: string, secretId: string, value: string) =>
    request<T.ProjectSecret>(`${v1(projectId)}/secrets/${secretId}/rotate`, { method: "POST", body: { value } }),
  revokeSecret: (projectId: string, secretId: string, reason: string) =>
    request<T.ProjectSecret>(`${v1(projectId)}/secrets/${secretId}/revoke`, { method: "POST", body: { reason } }),
  deleteSecret: (projectId: string, secretId: string) => request<void>(`${v1(projectId)}/secrets/${secretId}`, { method: "DELETE" }),
};

export const runs = {
  startReview: (projectId: string, body: {analysis_id:string;checks:string[]}, requestId:string) =>
    request<T.Run>(`${v1(projectId)}/review-runs`, {method:"POST",body,headers:{"Idempotency-Key":requestId}}),
  list: (projectId: string, params: { status?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<Page<T.Run>>(`${v1(projectId)}/runs${query(params)}`, { signal }),
  get: (projectId: string, runId: string, signal?: AbortSignal) => request<T.RunDetail>(`${v1(projectId)}/runs/${runId}`, { signal }),
  task: (projectId: string, runId: string, taskId: string, signal?: AbortSignal) =>
    request<T.TaskDetail>(`${v1(projectId)}/runs/${runId}/tasks/${taskId}`, { signal }),
  cancel: (projectId: string, runId: string) => request<T.Run>(`${v1(projectId)}/runs/${runId}/cancel`, { method: "POST" }),
  resume: (projectId: string, runId: string) => request<T.Run>(`${v1(projectId)}/runs/${runId}/resume`, { method: "POST" }),
};

export const planning = {
  /** engineering_plan@1 from an approved Engineering Brief snapshot (re-validated by the task when it runs). */
  start: (p: string, snapshotVersion: number) => request<T.Run>(`${v1(p)}/planning-runs`, { method: "POST", body: { snapshot_version: snapshotVersion } }),
};

export const artifacts = {
  list: (projectId: string, params: { limit?: number; offset?: number; artifact_type?: string } = {}, signal?: AbortSignal) =>
    request<Page<T.Json & { id: string; name: string; artifact_type: string; sha256: string; size_bytes: number; media_type: string; created_at: string; run_id: string | null }>>(
      `${v1(projectId)}/artifacts${query(params)}`, { signal }),
  contentUrl: (projectId: string, artifactId: string) => `/api/bs/${v1(projectId)}/artifacts/${artifactId}/content`,
};

export const intelligence = {
  overview: (p: string, signal?: AbortSignal) => request<T.IntelligenceOverview>(`${v1(p)}/intelligence`, { signal }),
  idea: (p: string, signal?: AbortSignal) => request<T.IdeaRevision>(`${v1(p)}/intelligence/idea`, { signal }),
  putIdea: (p: string, body: T.IdeaInput) => request<T.IdeaRevision>(`${v1(p)}/intelligence/idea`, { method: "PUT", body }),
  artifact: (p: string, kind: string, signal?: AbortSignal) => request<T.IntelligenceArtifact>(`${v1(p)}/intelligence/artifacts/${kind}`, { signal }),
  clarifications: (p: string, status?: string, signal?: AbortSignal) =>
    request<T.Clarification[]>(`${v1(p)}/intelligence/clarifications${query({ status })}`, { signal }),
  answer: (p: string, answers: { question_id: string; answer: string }[]) =>
    request<T.Clarification[]>(`${v1(p)}/intelligence/clarifications/answers`, { method: "POST", body: { answers } }),
  dismiss: (p: string, questionId: string, body: { reason?: string; assumption?: string }) =>
    request<T.Clarification>(`${v1(p)}/intelligence/clarifications/${questionId}/dismiss`, { method: "POST", body }),
  startBrief: (p: string) => request<T.BriefRun>(`${v1(p)}/intelligence/brief-runs`, { method: "POST" }),
  briefRun: (p: string, runId: string, signal?: AbortSignal) => request<T.BriefRun>(`${v1(p)}/intelligence/brief-runs/${runId}`, { signal }),
  approveBrief: (p: string, runId: string, body: { decision: "approved" | "rejected"; content_sha256: string; note?: string }) =>
    request<T.BriefRun>(`${v1(p)}/intelligence/brief-runs/${runId}/approval`, { method: "POST", body }),
  srsMarkdown: (p: string, version: number, signal?: AbortSignal) =>
    request<string>(`${v1(p)}/intelligence/srs/versions/${version}/markdown`, { signal, accept: "text" }),
};

export const repository = {
  relationshipChanges:(p:string,baseline:string,candidate:string,offset:number,signal?:AbortSignal) =>
    request<Page<{edge_id:string;kind:string;source_id:string;target_id:string;change:"added"|"removed";analysis_id:string;source_name:string;source_path:string|null;target_name:string;target_path:string|null}> & {counts:Record<string,number>;note:string;analyzer_version:string}>(`${v1(p)}/repository/relationship-comparison${query({baseline,candidate,offset,limit:50})}`,{signal}),
  compare: (p: string, baseline: string, candidate: string, offset: number, signal?: AbortSignal) =>
    request<Page<{path: string; change: "added" | "modified" | "removed"; before_sha256: string | null; after_sha256: string | null}> & {counts: Record<string,number>; note: string}>(
      `${v1(p)}/repository/comparison${query({baseline,candidate,offset,limit:50})}`, {signal}),
  imports: (p: string, signal?: AbortSignal) => request<Page<T.ImportRun> | T.ImportRun[]>(`${v1(p)}/repository/imports`, { signal }),
  importRun: (p: string, runId: string, signal?: AbortSignal) => request<T.ImportRun>(`${v1(p)}/repository/imports/${runId}`, { signal }),
  importGithub: (p: string, body: { repository_url: string; ref?: string | null }) =>
    request<T.ImportRun>(`${v1(p)}/repository/imports/github`, { method: "POST", body }),
  importArchive: (p: string, file: File) =>
    request<T.ImportRun>(`${v1(p)}/repository/imports/archive`, { method: "POST", rawBody: file, contentType: "application/zip", timeoutMs: 120_000 }),
  snapshots: (p: string, signal?: AbortSignal) => request<Page<T.Snapshot> | T.Snapshot[]>(`${v1(p)}/repository/snapshots`, { signal }),
  snapshot: (p: string, id: string, signal?: AbortSignal) => request<T.Snapshot>(`${v1(p)}/repository/snapshots/${id}`, { signal }),
  source: (p: string, id: string, path: string, startLine: number, signal?: AbortSignal) =>
    request<{ path: string; sha256: string; language: string; start_line: number; total_lines: number; lines: string[] }>(
      `${v1(p)}/repository/snapshots/${id}/source${query({ path, start_line: startLine })}`, { signal }),
  files: (p: string, id: string, params: { language?: string; path_prefix?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<Page<T.SnapshotFile>>(`${v1(p)}/repository/snapshots/${id}/files${query(params)}`, { signal }),
  analyses: (p: string, signal?: AbortSignal) => request<Page<T.Analysis> | T.Analysis[]>(`${v1(p)}/repository/analyses`, { signal }),
  analysis: (p: string, id: string, signal?: AbortSignal) => request<T.Analysis>(`${v1(p)}/repository/analyses/${id}`, { signal }),
  report: (p: string, id: string, kind: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/repository/analyses/${id}/reports/${kind}`, { signal }),
  findings: (p: string, id: string, signal?: AbortSignal) => request<Page<T.RepoFinding> & { note?: string }>(`${v1(p)}/repository/analyses/${id}/findings`, { signal }),
  docs: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/repository/analyses/${id}/docs`, { signal }),
  graph: (p: string, id: string, limit = 500, signal?: AbortSignal, scope:{q?:string;path_prefix?:string;node_kinds?:string;edge_kinds?:string}={}) => request<T.Graph>(`${v1(p)}/repository/analyses/${id}/graph${query({ limit,...scope })}`, { signal }),
  graphStats: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/repository/analyses/${id}/graph/stats`, { signal }),
  graphNode: (p: string, id: string, nodeId: string, signal?: AbortSignal) =>
    request<{ node: T.GraphNode; neighbors: T.GraphNode[]; edges: T.GraphEdge[]; truncated: boolean }>(
      `${v1(p)}/repository/analyses/${id}/graph/nodes/${encodeURIComponent(nodeId)}`, { signal }),
  graphSearch: (p: string, id: string, q: string, signal?: AbortSignal) =>
    request<T.Json>(`${v1(p)}/repository/analyses/${id}/graph/search${query({ q })}`, { signal }),
  graphTraverse: (p: string, id: string, params: { start: string; depth?: number; direction?: "out" | "in" | "both"; edge_kinds?: string; max_nodes?: number }, signal?: AbortSignal) =>
    request<T.GraphTraversal>(`${v1(p)}/repository/analyses/${id}/graph/traverse${query(params)}`, { signal }),
};

export const agents = {
  start: (p: string, body: {agent_id:string;version:number;input:T.Json;snapshot_version?:number}, requestId: string) =>
    request<T.AgentExecution>(`${v1(p)}/agent-executions`, {method:"POST",body,headers:{"Idempotency-Key":requestId}}),
  catalog: (signal?: AbortSignal) => request<{ items: T.AgentDefinition[] }>("v1/agents", { signal }),
  executions: (p: string, signal?: AbortSignal) => request<Page<T.AgentExecution>>(`${v1(p)}/agent-executions`, { signal }),
  execution: (p: string, id: string, signal?: AbortSignal) => request<T.AgentExecution>(`${v1(p)}/agent-executions/${id}`, { signal }),
  actions: (p: string, id: string, signal?: AbortSignal) => request<{ items: T.AgentAction[] }>(`${v1(p)}/agent-executions/${id}/actions`, { signal }),
  approvals: (p: string, id: string, signal?: AbortSignal) => request<{ items: T.AgentApproval[] }>(`${v1(p)}/agent-executions/${id}/approvals`, { signal }),
  /** Phase 11: every agent tool approval of the project (read-only; decisions use `decide`). */
  projectApprovals: (p: string, status?: "pending" | "approved" | "rejected" | "expired", signal?: AbortSignal) =>
    request<{ items: (T.AgentApproval & { execution_id: string; agent_id: string | null; requested_at: string })[] }>(
      `${v1(p)}/agent-approvals${query({ status })}`, { signal }),
  decide: (p: string, approvalId: string, body: { decision: "approved" | "rejected"; operation_sha256: string; note?: string }) =>
    request<T.Json>(`${v1(p)}/agent-approvals/${approvalId}/decision`, { method: "POST", body }),
};

export const sandbox = {
  workspaces: (p: string, signal?: AbortSignal) => request<Page<T.Workspace>>(`${v1(p)}/sandbox/workspaces`, { signal }),
  executions: (p: string, signal?: AbortSignal) => request<Page<T.SandboxJob>>(`${v1(p)}/sandbox/executions`, { signal }),
  execution: (p: string, id: string, signal?: AbortSignal) => request<T.SandboxJob & { tasks?: T.TaskSummary[] }>(`${v1(p)}/sandbox/executions/${id}`, { signal }),
  logs: (p: string, id: string, signal?: AbortSignal) => request<string>(`${v1(p)}/sandbox/executions/${id}/logs`, { signal, accept: "text" }),
  artifacts: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/sandbox/executions/${id}/artifacts`, { signal }),
  decide: (p: string, id: string, body: { decision: "approved" | "rejected"; spec_sha256: string; note?: string }) =>
    request<T.SandboxJob>(`${v1(p)}/sandbox/executions/${id}/approval`, { method: "POST", body }),
  cancel: (p: string, id: string) => request<T.SandboxJob>(`${v1(p)}/sandbox/executions/${id}/cancel`, { method: "POST" }),
};

export const quality = {
  runs: (p: string, params: { status?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<Page<T.QualityRun>>(`${v1(p)}/quality/runs${query(params)}`, { signal }),
  run: (p: string, id: string, signal?: AbortSignal) => request<T.QualityRun>(`${v1(p)}/quality/runs/${id}`, { signal }),
  start: (p: string, body: { snapshot_id?: string; workspace_id?: string; workspace_revision?: string; profile: string }) =>
    request<T.QualityRun>(`${v1(p)}/quality/runs`, { method: "POST", body }),
  gate: (p: string, id: string, signal?: AbortSignal) => request<{ current: T.GateDecision | null; history: T.GateDecision[] }>(`${v1(p)}/quality/runs/${id}/gate`, { signal }),
  checks: (p: string, id: string, signal?: AbortSignal) => request<{ items: T.QualityCheck[] }>(`${v1(p)}/quality/runs/${id}/checks`, { signal }),
  findings: (p: string, id: string, params: { severity?: string; check_id?: string; state?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<Page<T.QualityFinding>>(`${v1(p)}/quality/runs/${id}/findings${query(params)}`, { signal }),
  plan: (p: string, id: string, signal?: AbortSignal) => request<T.QualityPlan>(`${v1(p)}/quality/runs/${id}/plan`, { signal }),
  decidePlan: (p: string, id: string, body: { decision: "approved" | "rejected"; plan_sha256: string; note?: string }) =>
    request<T.QualityRun>(`${v1(p)}/quality/runs/${id}/approval`, { method: "POST", body }),
  reportUrl: (p: string, id: string, format: "json" | "markdown") => `/api/bs/${v1(p)}/quality/runs/${id}/report?format=${format}`,
  capabilities: (p: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/quality/capabilities`, { signal }),
  profiles: (p: string, signal?: AbortSignal) => request<{ items: T.Json[] }>(`${v1(p)}/quality/profiles`, { signal }),
  suppress: (p: string, fingerprint: string, body: { status: "suppressed" | "accepted_risk"; reason: string; expires_at?: string | null }) =>
    request<T.Json>(`${v1(p)}/quality/findings/${fingerprint}/suppression`, { method: "PUT", body }),
};

export const recovery = {
  cases: (p: string, signal?: AbortSignal) => request<Page<T.RecoveryCase>>(`${v1(p)}/recovery/cases`, { signal }),
  case: (p: string, id: string, signal?: AbortSignal) => request<T.RecoveryCase>(`${v1(p)}/recovery/cases/${id}`, { signal }),
  proposal: (p: string, id: string, proposalId: string, signal?: AbortSignal) =>
    request<T.RecoveryProposal>(`${v1(p)}/recovery/cases/${id}/proposals/${proposalId}`, { signal }),
  requestApproval: (p: string, id: string, proposalId: string) =>
    request<T.Json>(`${v1(p)}/recovery/cases/${id}/proposals/${proposalId}/request-approval`, { method: "POST" }),
  decide: (p: string, id: string, proposalId: string, body: { decision: "approved" | "rejected"; proposal_sha256: string; acknowledge_high_risk?: boolean; note?: string }) =>
    request<T.Json>(`${v1(p)}/recovery/cases/${id}/proposals/${proposalId}/approval`, { method: "POST", body }),
  start: (p: string, id: string) => request<T.Json>(`${v1(p)}/recovery/cases/${id}/start`, { method: "POST" }),
  events: (p: string, id: string, signal?: AbortSignal) =>
    request<{ state_history: { seq: number; from_state: string | null; to_state: string; actor: string; reason: string; created_at: string }[]; run_events: T.Json[] }>(
      `${v1(p)}/recovery/cases/${id}/events`, { signal }),
  fromQuality: (p: string, body: { quality_run_id: string; finding_ids?: string[]; check_ids?: string[]; description?: string }) =>
    request<T.RecoveryCase>(`${v1(p)}/recovery/cases/from-quality`, { method: "POST", body }),
  verification: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/recovery/cases/${id}/verification`, { signal }),
  comparison: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/recovery/cases/${id}/comparison`, { signal }),
  rollback: (p: string, id: string, reason: string) => request<T.Json>(`${v1(p)}/recovery/cases/${id}/rollback`, { method: "POST", body: { reason } }),
};

export const delivery = {
  capabilities: (p: string, signal?: AbortSignal) => request<T.DeliveryCapabilities>(`${v1(p)}/delivery/capabilities`, { signal }),
  policies: (p: string, signal?: AbortSignal) => request<{ effective: T.Json; effective_version: string; versions: T.Json[] }>(`${v1(p)}/delivery/policies`, { signal }),
  repositories: (p: string, signal?: AbortSignal) => request<{ items: T.DeliveryRepository[] }>(`${v1(p)}/delivery/repositories`, { signal }),
  branches: (p: string, repoId: string, signal?: AbortSignal) =>
    request<{ items: { name: string; sha: string; protected: boolean; default: boolean }[] }>(`${v1(p)}/delivery/repositories/${repoId}/branches`, { signal }),
  cases: (p: string, params: { state?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<Page<T.DeliveryCase>>(`${v1(p)}/delivery/cases${query(params)}`, { signal }),
  case: (p: string, id: string, signal?: AbortSignal) => request<T.DeliveryCase>(`${v1(p)}/delivery/cases/${id}`, { signal }),
  events: (p: string, id: string, signal?: AbortSignal) =>
    request<{ items: { seq: number; from: string | null; to: string; actor: string; reason: string; at: string }[] }>(`${v1(p)}/delivery/cases/${id}/events`, { signal }),
  changeset: (p: string, id: string, signal?: AbortSignal) => request<T.Changeset>(`${v1(p)}/delivery/cases/${id}/changeset`, { signal }),
  approveChangeset: (p: string, id: string, body: { decision: "approved" | "rejected"; changeset_sha256: string; note?: string }) =>
    request<T.Json>(`${v1(p)}/delivery/cases/${id}/approval`, { method: "POST", body }),
  report: (p: string, id: string, signal?: AbortSignal) => request<T.DeliveryReport>(`${v1(p)}/delivery/cases/${id}/report`, { signal }),
  reportUrl: (p: string, id: string) => `/api/bs/${v1(p)}/delivery/cases/${id}/report?format=markdown`,
  releases: (p: string, signal?: AbortSignal) => request<{ items: T.Release[] }>(`${v1(p)}/delivery/releases`, { signal }),
  release: (p: string, id: string, signal?: AbortSignal) => request<T.Release>(`${v1(p)}/delivery/releases/${id}`, { signal }),
  provenance: (p: string, id: string, signal?: AbortSignal) => request<T.Json>(`${v1(p)}/delivery/releases/${id}/provenance`, { signal }),
  approveRelease: (p: string, id: string, body: { artifact_sha256: string; note?: string }) =>
    request<T.Release>(`${v1(p)}/delivery/releases/${id}/approval`, { method: "POST", body }),
  targets: (p: string, signal?: AbortSignal) => request<{ items: T.DeliveryTarget[] }>(`${v1(p)}/delivery/targets`, { signal }),
  environments: (p: string, signal?: AbortSignal) => request<{ items: T.DeliveryEnvironment[] }>(`${v1(p)}/delivery/environments`, { signal }),
  secretRefs: (p: string, signal?: AbortSignal) => request<{ items: T.Json[] }>(`${v1(p)}/delivery/secret-refs`, { signal }),
  deployments: (p: string, signal?: AbortSignal) => request<{ items: T.Deployment[] }>(`${v1(p)}/delivery/deployments`, { signal }),
  deployment: (p: string, id: string, signal?: AbortSignal) => request<T.Deployment>(`${v1(p)}/delivery/deployments/${id}`, { signal }),
  approveDeployment: (p: string, id: string, body: { decision: "approved" | "rejected"; plan_sha256: string; note?: string }) =>
    request<T.Json>(`${v1(p)}/delivery/deployments/${id}/approval`, { method: "POST", body }),
  rollback: (p: string, id: string, reason: string) => request<T.Json>(`${v1(p)}/delivery/deployments/${id}/rollback`, { method: "POST", body: { reason } }),
};
