/**
 * Frontend view of the BuildSphere API (Phase 10). These types describe the fields the UI uses, taken from the backend's
 * OpenAPI schema and from responses captured from the real backend (src/test/fixtures/api). The backend is
 * authoritative; unknown extra fields are allowed and ignored.
 */

export type Json = Record<string, unknown>;

// ── Platform ────────────────────────────────────────────────────────────────
export interface User {
  id: string;
  email: string;
  name: string;
  status: string;
  created_at: string;
}
export interface Organization {
  id: string;
  name: string;
  slug: string;
  created_at: string;
}
export interface Membership {
  organization: Organization;
  role: "owner" | "admin" | "member" | string;
}
export interface Member {
  id: string;
  role: string;
  user: User;
  created_at: string;
}
export interface Project {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  status: string;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface CopilotTurn {
  id: string;
  question: string;
  answer: string | null;
  status: "pending" | "failed" | "complete" | "cancelled";
  provider: string;
  failure_code?: string | null;
  context: { project: string; page: string; path?: string; analysis_id?: string; node_id?: string; run_id?: string; search_status?: string; search_matches?: string; project_decision_ids?:string[]; citations?: {path:string;sha256:string;line:number;end_line?:number}[] };
  created_at: string;
}
export interface ProjectDecision {
  id:string; title:string; decision:string; rationale:string; created_by:string|null;
  analysis_id:string|null; supersedes_id:string|null; superseded_by:string|null; created_at:string;
}
export interface AuditLog {
  id: string;
  organization_id: string | null;
  user_id: string | null;
  project_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  metadata: Json;
  created_at: string;
}
export interface Budget {
  id: string;
  scope_type: string;
  scope_id: string;
  period: string;
  limit_requests: number | null;
  limit_tokens: number | null;
  limit_cost_micros: number | null;
  enabled: boolean;
  updated_at: string;
}
export interface BudgetWrite {
  scope_type: "organization" | "project" | "member" | "run" | "task";
  scope_id?: string | null;
  period: "hour" | "day" | "month" | "total";
  limit_requests?: number | null;
  limit_tokens?: number | null;
  limit_cost_micros?: number | null;
  enabled?: boolean;
}
export interface OrganizationUsage {
  provider_attempts: number;
  input_tokens: number;
  output_tokens: number;
  known_cost_micros: number;
  attempts_with_estimated_usage: number;
  attempts_with_unknown_cost: number;
  pending_reservations: number;
  cost_basis: string;
  projects: { project_id: string | null; provider_attempts: number; tokens: number }[];
}
export interface SecretProvider {
  provider: string;
  production_grade: boolean;
  configured: boolean;
}
export interface ProjectSecret {
  id: string;
  reference: string;
  name: string;
  purpose: "repository" | "deployment" | "provider" | "other";
  provider: string;
  project_id: string;
  environment_id: string | null;
  version: number;
  state: "active" | "revoked" | "deleted" | string;
  created_at: string;
  rotated_at: string | null;
  revoked_at: string | null;
  last_accessed_at: string | null;
  access_count: number;
}
export interface UsageEntry {
  id: string;
  provider: string;
  model: string;
  status: string;
  outcome: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_micros: number | null;
  cost_known: boolean;
  run_id: string | null;
  started_at: string;
}
export interface UsageWindow {
  requests?: number;
  input_tokens?: number;
  output_tokens?: number;
  cost_micros?: number;
  [k: string]: unknown;
}
export interface ProjectUsage {
  summary: Record<string, UsageWindow>;
  entries_with_unknown_cost: number;
  total: number;
  entries: UsageEntry[];
}

// ── Boom ────────────────────────────────────────────────────────────────────
export interface TaskSummary {
  id: string;
  key: string;
  task_type: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  next_attempt_at: string | null;
  deadline_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}
export interface Run {
  id: string;
  project_id: string;
  workflow_type: string;
  workflow_version: number;
  status: string;
  input: Json;
  error_code: string | null;
  error_message: string | null;
  cancel_requested_at: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  created_by?: string | null;
  /** Phase 11: the domain system that owns this run (its cancel/resume go through that system), null for generic runs. */
  managed_by?: string | null;
  spec_snapshot_version?: number | null;
  spec_snapshot_sha256?: string | null;
}
export interface RunDetail extends Run {
  tasks: TaskSummary[];
  dependencies?: { source: string; target: string; condition: string }[] | null;
}
export interface TaskAttempt {
  attempt_number: number;
  worker_id: string;
  status: string;
  error_code: string | null;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
}
export interface TaskDetail extends TaskSummary {
  attempts?: TaskAttempt[];
  result?: Json | null;
  depends_on?: { task: string; condition?: string }[];
  [k: string]: unknown;
}

// ── Intelligence ────────────────────────────────────────────────────────────
export interface IdeaInput {
  title: string;
  description: string;
  problem_statement?: string | null;
  target_users?: string[];
  business_goals?: string[];
  desired_features?: string[];
  constraints?: string[];
  preferred_technologies?: string[];
  budget?: string | null;
  timeline?: string | null;
}
export interface IdeaRevision {
  id: string;
  revision: number;
  content: IdeaInput;
  created_at: string;
}
export interface IntelligenceArtifact {
  id: string;
  kind: string;
  version: number;
  schema_version: string;
  idea_revision: number;
  content_sha256: string;
  generated_by: string;
  provider?: string | null;
  model?: string | null;
  created_at: string;
  content: Json;
  warnings?: unknown[];
  stale?: boolean;
}
export interface IntelligenceOverview {
  idea_revision: number | null;
  clarification_revision: number | null;
  clarifications: { open: number; open_blocking: number; answered: number; dismissed: number };
  artifacts: Record<string, Json | null>;
}
export interface Clarification {
  id: string;
  category: string;
  question: string;
  reason: string;
  priority: string;
  blocks_architecture: boolean;
  status: string;
  source: string;
  dismissal_reason: string | null;
  answers?: { answer: string; created_at: string }[];
}
export interface BriefRun extends RunDetail {
  approval: string;
  snapshot: {
    artifact_id: string;
    content_sha256: string;
    version: number;
    ready_for_planning: boolean;
    validation_status: string;
  } | null;
}

// ── Project Intelligence ────────────────────────────────────────────────────
export interface ImportRun extends RunDetail {
  snapshot_id: string | null;
  analysis_id: string | null;
  reused_snapshot?: boolean;
}
export interface Snapshot {
  id: string;
  source_type: string;
  repository_url: string | null;
  ref: string | null;
  commit_sha: string | null;
  file_count: number;
  total_bytes: number;
  languages: Record<string, number>;
  skipped: Record<string, number>;
  status: string;
  manifest_sha256: string;
  created_at: string;
}
export interface SnapshotFile {
  path: string;
  language: string;
  category: string;
  content_status: string;
  size_bytes: number;
  line_count: number | null;
  sha256: string | null;
}
export interface Analysis {
  id: string;
  snapshot_id: string;
  status: string;
  analyzer_version: string;
  steps: Record<string, string>;
  stats: Json;
  created_at: string;
  completed_at: string | null;
}
export interface RepoFinding {
  id: string;
  rule: string;
  title: string;
  description: string;
  severity: string;
  confidence: string;
  category: string;
  recommendation: string;
  static_indicator: boolean;
  evidence: Json[];
}
export interface GraphNode {
  id: string;
  kind: string;
  name: string;
  path: string | null;
  line_start: number | null;
  line_end: number | null;
  attrs: Json;
  depth?: number;
}
export interface GraphEdge {
  id: string;
  kind: string;
  source: string;
  target: string;
  evidence: Json;
}
export interface Graph {
  schema: string;
  analysis_id: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  total_nodes: number;
  statistics: { nodes: number; edges: number; nodes_by_kind: Record<string, number>; edges_by_kind: Record<string, number>; truncated: Json };
}
export interface GraphTraversal {
  root: string;
  depth: number;
  direction: "out" | "in" | "both";
  truncated: boolean;
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// ── Agents ──────────────────────────────────────────────────────────────────
export interface AgentDefinition {
  agent_id: string;
  version: number;
  description: string;
  capabilities: string[];
  permissions: string[];
  tools: string[];
  max_steps: number;
  max_total_tokens: number;
  timeout_seconds: number;
  snapshot?: "required" | "optional" | "none";
}
export interface AgentAction {
  seq: number;
  step: number;
  kind: string;
  tool: string | null;
  status: string;
  error_code: string | null;
  duration_ms: number | null;
  input_sha256: string | null;
  input?: Json;
  result?: Json;
}
export interface AgentExecution {
  execution_id: string;
  agent_id: string;
  agent_version: number;
  status: string;
  completion_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  steps_used: number;
  run_id: string;
  output: Json | null;
  usage: { requests: number; tokens: number; cost_micros: number; failed_requests: number };
  actions: AgentAction[];
  created_at: string;
  completed_at: string | null;
}
export interface AgentApproval {
  id: string;
  status: string;
  tool?: string;
  operation_sha256: string;
  expires_at?: string | null;
  [k: string]: unknown;
}

// ── Sandbox ─────────────────────────────────────────────────────────────────
export interface Workspace {
  id: string;
  snapshot_id: string;
  revision: number;
  revision_sha256: string;
  status: string;
  file_count: number;
  total_bytes: number;
  expires_at: string;
  cleaned_at: string | null;
  created_at: string;
}
export interface SandboxJob {
  id: string;
  run_id: string;
  status: string;
  purpose: string;
  image: string;
  command: string[];
  spec_sha256: string;
  requires_approval: boolean;
  approval_reasons: string[];
  approval_source: string | null;
  approved: boolean;
  runtime_profile: string;
  backend: string | null;
  limits: Record<string, number>;
  network: { mode: string; egress_allowlist: string[] };
  exit_code: number | null;
  failure_code: string | null;
  failure_message: string | null;
  cleanup_status: string;
  duration_ms: number | null;
  output_artifact_ids: string[];
  created_at: string;
  completed_at: string | null;
}

// ── Quality ─────────────────────────────────────────────────────────────────
export type GateOutcome = "PASS" | "FAIL" | "BLOCKED" | "INCOMPLETE" | "NOT_APPLICABLE";
export interface QualityRun {
  id: string;
  run_id: string;
  status: string;
  profile: { id: string; version: number };
  gate_outcome: GateOutcome | null;
  revision_sha256: string;
  plan_sha256: string | null;
  requires_approval: boolean;
  approval_reasons: string[];
  approved: boolean;
  approval_source: string | null;
  check_status_counts: Record<string, number>;
  input: Json;
  failure_code: string | null;
  failure_message: string | null;
  created_at: string;
  completed_at: string | null;
}
export interface QualityCheck {
  id: string;
  check_id: string;
  family: string;
  required: boolean;
  status: string;
  reason_code: string | null;
  summary: string | null;
  duration_ms: number | null;
  tool: Json;
}
export interface QualityFinding {
  id: string;
  fingerprint: string;
  check_id: string;
  rule: string;
  title: string;
  severity: string;
  status?: string;
  path: string | null;
  line_start: number | null;
  line_end?: number | null;
  message?: string;
  evidence?: Json;
  [k: string]: unknown;
}
export interface GateDecision {
  id: string;
  outcome: GateOutcome;
  trigger: string;
  policy_version: string;
  decision: Json;
  created_at: string;
}
export interface QualityPlan {
  plan_sha256: string;
  requires_approval: boolean;
  approval_reasons: string[];
  approved: boolean;
  executions: { check_id: string; command_sha256: string; image: string; purpose: string; network: string; limits: Json }[];
  checks: Record<string, Json>;
}

// ── Recovery ────────────────────────────────────────────────────────────────
export interface RecoveryCase {
  id: string;
  state: string;
  outcome: string | null;
  category: string;
  severity: string;
  description: string;
  origin: string;
  quality_run_id: string | null;
  base_revision_sha256: string;
  current_revision_sha256: string;
  current_proposal_id: string | null;
  classification: Json;
  diagnosis: Json;
  failure_code: string | null;
  failure_message: string | null;
  created_at: string;
  completed_at: string | null;
  proposals?: { id: string; revision: number; status: string; risk: string; proposal_sha256: string }[];
  attempts?: Json[];
}
export interface RecoveryProposal {
  id: string;
  case_id: string;
  revision: number;
  status: string;
  risk: string;
  risk_reasons: string[];
  proposal_sha256: string;
  hash_valid: boolean;
  generated_by: string;
  base_revision_sha256: string;
  expected_revision_sha256: string;
  files: { path: string; op: string; reason: string; base_sha256: string | null; new_sha256: string | null }[];
  diffs: Record<string, string>;
  explanation: Json;
  apply_plan: Json;
  verification_plan: Json;
  approvals: Json[];
}

// ── Delivery ────────────────────────────────────────────────────────────────
export interface DeliveryApproval {
  id: string;
  stage: string;
  subject_id: string | null;
  subject_sha256: string;
  decision: string;
  note: string | null;
  decided_by: string;
  created_at: string;
  invalidated_at: string | null;
  invalidation_reason: string | null;
}
export interface EligibilityCheck {
  check: string;
  ok: boolean;
  detail: string;
}
export interface DeliveryCase {
  id: string;
  state: string;
  state_version?: number;
  stage: string;
  quality_run_id: string;
  gate_decision_id: string | null;
  recovery_case_id: string | null;
  revision_sha256: string;
  repository_id: string;
  branch: string;
  branch_mode: string;
  base_head_sha: string | null;
  changeset_sha256: string | null;
  changeset_summary: Record<string, number> | null;
  commit_sha: string | null;
  commit_message: string;
  pushed_at: string | null;
  eligibility: { eligible?: boolean; checks?: EligibilityCheck[]; problems?: { code: string; message: string }[]; waiver_used?: boolean };
  waiver: Json;
  policy_version: string;
  current_release_id: string | null;
  current_deployment_id: string | null;
  outcome: string | null;
  failure_code: string | null;
  failure_message: string | null;
  validation_run_id: string | null;
  created_at: string;
  completed_at: string | null;
  approvals?: DeliveryApproval[];
  releases?: { id: string; version: string; state: string; artifact_sha256: string | null }[];
  deployments?: { id: string; kind: string; state: string; environment_id: string }[];
}
export interface ChangesetFile {
  path: string;
  op: string;
  status: string;
  new_git_sha: string | null;
  size_bytes?: number;
}
export interface Changeset {
  schema: string;
  case_id: string;
  repository: string;
  provider: string;
  branch: string;
  branch_mode: string;
  base_branch: string;
  target_head_sha: string;
  changeset_sha256: string;
  commit_message: string;
  files: ChangesetFile[];
  conflicts: { path: string; op: string; reason: string }[];
  problems: { code: string; path: string; message: string }[];
  summary: Record<string, number>;
  diffs?: Record<string, string>;
  verified: boolean;
}
export interface DeliveryRepository {
  id: string;
  provider: string;
  full_name: string;
  default_branch: string;
  private: boolean;
  status: string;
  credential_ref_set: boolean;
}
export interface Release {
  id: string;
  case_id: string;
  identity: string;
  version: string;
  state: string;
  commit_sha: string;
  revision_sha256: string;
  quality_run_id: string;
  notes: string;
  artifact_id: string | null;
  artifact_sha256: string | null;
  provenance_artifact_id: string | null;
  approved_by: string | null;
  approved_at: string | null;
  failure_code: string | null;
  created_at: string;
}
export interface DeliveryTarget {
  id: string;
  name: string;
  provider: string;
  config: Json;
  allowed_hosts: string[];
  health_url: string | null;
  status: string;
}
export interface DeliveryEnvironment {
  id: string;
  name: string;
  kind: "development" | "staging" | "production";
  target_id: string;
  requires_approval: boolean;
  deployers: string;
  rollback: string;
}
export interface HealthResult {
  status: "PASS" | "FAIL" | "INCOMPLETE";
  checks: Json[];
  checked_at: string;
}
export interface Deployment {
  id: string;
  case_id: string;
  release_id: string;
  environment_id: string;
  target_id: string;
  kind: "deploy" | "rollback";
  state: string;
  plan: Json & { environment?: { name: string; kind: string }; target?: { name: string; provider: string }; requires_approval?: boolean; release_version?: string };
  plan_sha256: string;
  artifact_sha256: string;
  provider_deployment_id: string | null;
  url: string | null;
  status_detail: Json;
  health: Partial<HealthResult>;
  rollback_of_id: string | null;
  approval_id: string | null;
  created_at: string;
  completed_at: string | null;
}
export interface DeliveryCapabilities {
  repository_providers: Record<string, Json>;
  deployment_providers: Record<string, { available: boolean; live: boolean }>;
  live_deployment_providers: string[];
  secret_provider: string;
  build: { ecosystems: string[]; artifact: string; wheels: boolean; sandbox_backend: string };
  force_push: boolean;
  history_rewrite: boolean;
}
export interface DeliveryReport {
  schema: string;
  integrations: string[];
  limitations: string[];
  chain: Json;
  history: { seq: number; from: string | null; to: string; actor: string; reason: string; at: string }[];
}
