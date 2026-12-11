import { query, request } from "./client";
import type { Project } from "./types";

export interface WorkspaceEntry {
  project: Project;
  analysis_state: string;
  source: { id:string;source_type:string;ref:string|null;commit_sha:string|null;manifest_sha256:string;file_count:number;languages:Record<string,number>;created_at:string }|null;
  analysis_id:string|null;
  run:{id:string;status:string;updated_at:string;stages:{key:string;status:string}[];error_code:string|null}|null;
  preview:{path:string;language:string}[];
  recent:{tool:string;version_id:string|null;last_opened_at:string;href:string}|null;
}
export interface WorkspacePage {
  items:WorkspaceEntry[];total:number;limit:number;offset:number;summary:Record<string,number>;
  recent:WorkspaceEntry[];attention:WorkspaceEntry[];
  activity:{action:string;project_id:string;project_name:string;created_at:string}[];
}
export interface PortfolioFilters {q:string;state:string;language:string;archived:string;sort:string;offset:number;limit:number}
export interface EntryClassification {kind:string;normalized:string;duplicates:{id:string;name:string;archived:boolean}[];fetched:false}
export const workspaceApi={
  project:(project:string,signal?:AbortSignal)=>request<WorkspaceEntry>(`platform/projects/${project}/workspace`,{signal}),
  portfolio:(organization:string,filters:PortfolioFilters,signal?:AbortSignal)=>request<WorkspacePage>(`platform/organizations/${organization}/workspace${query({...filters})}`,{signal}),
  visit:(project:string,tool:string,version:string|null,observedAt:string)=>request<{recorded:boolean}>(`platform/projects/${project}/visit`,{method:"POST",body:{tool,version_id:version,observed_at:observedAt},keepalive:true}),
  classify:(organization:string,text:string)=>request<EntryClassification>(`platform/organizations/${organization}/workspace/classify`,{method:"POST",body:{text}}),
  restore:(project:string)=>request<Project>(`platform/projects/${project}/restore`,{method:"POST"}),
};

export const analysisLabels:Record<string,string>={needs_source:"No source yet",pending_analysis:"Analysis pending",queued:"Analysis queued",running:"Analyzing source",ready:"Source ready",failed:"Analysis failed",cancelled:"Analysis cancelled",cancelling:"Cancellation requested",waiting_approval:"Approval needed"};
