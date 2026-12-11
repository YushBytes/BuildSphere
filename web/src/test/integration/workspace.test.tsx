import {render,screen,waitFor} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {beforeEach,expect,it,vi} from "vitest";
import {baseRoutes,fixture,mockApi,navigation,renderPage} from "@/test/utils";
import type {WorkspaceEntry,WorkspacePage} from "@/lib/api/workspace";
import {Workspace} from "@/components/workspace/workspace";
import {SourcePreview} from "@/components/workspace/source-preview";
import {VisitTracker} from "@/components/workspace/visit-tracker";

vi.mock("next/navigation",async()=>(await import("@/test/utils")).navigationMock());
beforeEach(()=>{navigation.params={};navigation.pathname="/";navigation.search=new URLSearchParams();navigation.replace.mockReset();window.localStorage.clear();});
const organization=()=>fixture<{organization:{id:string}}[]>("platform_organizations")[0]!.organization.id;
const route=()=>`GET platform/organizations/${organization()}/workspace`;

it("shows a genuine empty state and no invented analysis",async()=>{
  mockApi({...baseRoutes(),[route()]:{...fixture<WorkspacePage>("workspace_portfolio"),items:[],summary:{total:0},total:0}});
  renderPage(<Workspace/>);
  expect(await screen.findByRole("link",{name:"Create your first project"})).toBeInTheDocument();
  expect(screen.queryByRole("region",{name:"Continue working"})).not.toBeInTheDocument();
  expect(screen.queryByText("Source ready",{selector:"span"})).not.toBeInTheDocument();
});

it("normalizes invalid discovery URL values and sends bounded requests",async()=>{
  navigation.search=new URLSearchParams("state=fiction&sort=fiction&offset=-30");
  const {calls}=mockApi({...baseRoutes()});renderPage(<Workspace libraryOnly/>);
  expect(await screen.findByRole("textbox",{name:"Search projects"})).toBeInTheDocument();
  const call=calls.find(c=>c.path.includes("/workspace?"));
  expect(call?.path).toContain("state=all");expect(call?.path).toContain("sort=activity");expect(call?.path).toContain("offset=0");expect(call?.path).toContain("limit=12");
});

it("classifies a repository only on request and offers a real existing-project destination",async()=>{
  const {calls}=mockApi({...baseRoutes(),[`POST platform/organizations/${organization()}/workspace/classify`]:{kind:"github",normalized:"https://github.com/example/relay",duplicates:[{id:"p",name:"Existing source",archived:false}],fetched:false}});
  renderPage(<Workspace/>);
  const input=await screen.findByRole("textbox",{name:"What would you like to work on?"});
  expect(calls.filter(c=>c.method==="POST")).toHaveLength(0);
  await userEvent.type(input,"https://github.com/example/relay");await userEvent.click(screen.getByRole("button",{name:/^Continue$/}));
  expect(await screen.findByRole("link",{name:"Open Existing source"})).toHaveAttribute("href","/projects/p");
  expect(calls.filter(c=>c.method==="POST")).toHaveLength(1);
  expect(calls.find(c=>c.method==="POST")?.body).toEqual({text:"https://github.com/example/relay"});
});

it("keeps backend errors separate from an empty collection and offers retry",async()=>{
  mockApi({...baseRoutes(),[route()]:()=>Response.json({detail:"Controlled service outage"},{status:503})});
  renderPage(<Workspace libraryOnly/>);
  expect(await screen.findByRole("button",{name:/Retry/},{timeout:12000})).toBeInTheDocument();
  await waitFor(()=>expect(screen.queryByText("Create a place for your work")).not.toBeInTheDocument());
},15000);

it("renders source-derived previews without creating a WebGL canvas and uses a neutral unknown state",()=>{
  const entry=fixture<WorkspaceEntry>("workspace_project");
  const view=render(<SourcePreview entry={entry}/>);
  expect(screen.getByText("No analyzed source preview yet.")).toBeInTheDocument();
  view.rerender(<SourcePreview entry={{...entry,source:{id:"s",source_type:"archive",ref:null,commit_sha:null,manifest_sha256:"a".repeat(64),file_count:2,languages:{Python:2},created_at:"2026-12-11"},preview:[{path:"app/routes.py",language:"Python"},{path:"lib/core.py",language:"Python"}]}}/>);
  expect(screen.getByRole("img")).toHaveAccessibleName(/2 sampled paths across 2 files/);
  expect(document.querySelectorAll("canvas")).toHaveLength(0);
});

it("lets a pending navigation write finish after unmount without losing the selected version",async()=>{
  navigation.params={projectId:"11111111-2222-4333-8444-555555555555"};
  navigation.pathname="/projects/11111111-2222-4333-8444-555555555555/repository";
  navigation.search=new URLSearchParams("version=22222222-2222-4333-8444-555555555555");
  const {fn}=mockApi(baseRoutes());
  let sent:RequestInit|undefined;
  let finish:((response:Response)=>void)|undefined;
  const pending=new Promise<Response>(resolve=>{finish=resolve;});
  vi.stubGlobal("fetch",vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
    if(String(input).endsWith("/visit")){sent=init;return pending;}
    return fn(input,init);
  }));
  const view=renderPage(<VisitTracker/>);
  await waitFor(()=>expect(sent).toBeDefined());
  view.unmount();
  expect(sent?.keepalive).toBe(true);
  expect((sent?.signal as AbortSignal).aborted).toBe(false);
  expect(JSON.parse(String(sent?.body)).version_id).toBe("22222222-2222-4333-8444-555555555555");
  finish?.(Response.json({recorded:true}));
});
