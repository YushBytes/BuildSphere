import {expect,it} from "vitest";
import {projectTimeline} from "./project-timeline";

it("orders real audit and workflow timestamps consistently across UTC representations",() => {
  const audit=[{id:"audit",action:"decision.recorded",resource_type:"decision",created_at:"2026-12-09T02:00:00"}];
  const run={id:"run",workflow_type:"review",status:"completed",created_at:"2026-12-09T00:00:00Z",completed_at:"2026-12-09T03:00:00+02:00"};
  expect(projectTimeline(audit,[run]).map(event => event.id)).toEqual(["audit/audit","run/run/completed","run/run/created"]);
});
it("does not invent completion events and excludes invalid timestamps",() => {
  const result=projectTimeline([{id:"bad",action:"unknown",resource_type:"record",created_at:"invalid"}],[{id:"run",workflow_type:"review",status:"running",created_at:"2026-12-09T00:00:00Z",completed_at:null}]);
  expect(result.map(event => event.id)).toEqual(["run/run/created"]);
  expect(projectTimeline([],[])).toEqual([]);
});
