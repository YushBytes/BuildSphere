import {request} from "./client";
import type {Analysis,ImportRun,Json,Snapshot} from "./types";

export type SourceMode="github"|"archive"|"folder"|"website"|"api";
export interface AcquisitionCapabilities {analyzer_version:string;limits:{archive_bytes:number;file_bytes:number;files:number;api_document_bytes:number};languages:Record<string,string>;other_languages:string;private_repository_access:string}
export interface AcquisitionPreview {kind:string;url:string;destination:string;verified:boolean;commit_sha?:string;ref?:string;matching_versions?:string[];repository?:{full_name:string;default_branch:string;size_kb:number;visibility:string;description:string};note:string;scope?:string}
export interface AcquisitionSummary {analysis:Analysis;snapshot:Snapshot;source_scope:string;overview:{files?:number;analyzed_files?:number};coverage:{by_support?:Record<string,number>;by_parser?:Record<string,number>;symbols_extracted?:number;diagnostics?:{path:string;support:string;error:string}[];api_specifications?:Json[];public_observations?:Json[];note?:string};technology_stack:{name:string;role:string;basis:string;evidence:{path:string;line:number|null;via:string}[]}[];unknowns:{inventory_only_languages?:Record<string,number>;heuristic_languages?:string[];partial_languages?:string[];not_analyzed?:string};graph:{nodes?:number;edges?:number;truncated?:boolean};note:string}
const base=(project:string)=>`v1/projects/${project}/repository`;
export const acquisition={
 capabilities:(p:string,signal?:AbortSignal)=>request<AcquisitionCapabilities>(`${base(p)}/acquisition/capabilities`,{signal}),
 preview:(p:string,body:{kind:"github"|"website";url:string;ref?:string|null;credential_ref?:string|null})=>request<AcquisitionPreview>(`${base(p)}/acquisition/preview`,{method:"POST",body,timeoutMs:60000,retries:0}),
 github:(p:string,body:{repository_url:string;ref:string|null;expected_commit_sha?:string;credential_ref?:string},key:string)=>request<ImportRun>(`${base(p)}/imports/github`,{method:"POST",body,headers:{"Idempotency-Key":key}}),
 archive:(p:string,file:File,key:string)=>request<ImportRun>(`${base(p)}/imports/archive`,{method:"POST",rawBody:file,contentType:"application/octet-stream",timeoutMs:120000,headers:{"Idempotency-Key":key}}),
 specification:(p:string,text:string,key:string)=>request<ImportRun>(`${base(p)}/imports/specification`,{method:"POST",rawBody:text,contentType:"application/yaml",headers:{"Idempotency-Key":key}}),
 website:(p:string,url:string,key:string)=>request<ImportRun>(`${base(p)}/imports/website`,{method:"POST",body:{url},headers:{"Idempotency-Key":key}}),
 cancel:(p:string,run:string)=>request<ImportRun>(`${base(p)}/imports/${run}/cancel`,{method:"POST"}),
 reanalyze:(p:string,snapshot:string,key:string)=>request<ImportRun>(`${base(p)}/snapshots/${snapshot}/reanalyze`,{method:"POST",headers:{"Idempotency-Key":key}}),
 summary:(p:string,analysis:string,signal?:AbortSignal)=>request<AcquisitionSummary>(`${base(p)}/acquisition/summary/${analysis}`,{signal}),
};

// In-memory, single-use handoff. Raw pasted source is never placed in URLs or browser storage.
let draft:{user:string;project:string;mode:SourceMode;text:string;expires:number}|null=null;
export function setAcquisitionDraft(user:string,project:string,mode:SourceMode,text:string){draft={user,project,mode,text:text.slice(0,12000),expires:Date.now()+60000};}
export function peekAcquisitionDraft(user:string,project:string){return draft&&draft.user===user&&draft.project===project&&draft.expires>Date.now()?draft:null;}
export function takeAcquisitionDraft(user:string,project:string){const value=draft;draft=null;return value&&value.user===user&&value.project===project&&value.expires>Date.now()?value:null;}
