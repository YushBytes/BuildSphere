import type {AuditLog,Run} from "./api/types";

export function projectTimeline(audit:Pick<AuditLog,"id"|"action"|"resource_type"|"created_at">[],runs:Pick<Run,"id"|"workflow_type"|"status"|"created_at"|"completed_at">[]) {
  const events=audit.map(row => ({id:`audit/${row.id}`,kind:"audit" as const,resourceId:row.id,title:row.action,detail:row.resource_type,date:row.created_at}));
  const workflowEvents=runs.flatMap(run => [
    {id:`run/${run.id}/created`,kind:"workflow" as const,resourceId:run.id,title:`${run.workflow_type} created`,detail:`Current state: ${run.status}`,date:run.created_at},
    ...(run.completed_at ? [{id:`run/${run.id}/completed`,kind:"workflow" as const,resourceId:run.id,title:`${run.workflow_type} ${run.status}`,detail:"Recorded completion",date:run.completed_at}] : []),
  ]);
  return [...events,...workflowEvents].map(event => ({...event,time:Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(event.date) ? event.date : `${event.date}Z`)}))
    .filter(event => Number.isFinite(event.time)).sort((a,b) => b.time-a.time || a.id.localeCompare(b.id)).slice(0,24);
}
