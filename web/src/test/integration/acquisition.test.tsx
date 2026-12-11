import {screen,waitFor} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {beforeEach,expect,it,vi} from "vitest";
import {AcquisitionWorkbench} from "@/components/acquisition/workbench";
import {baseRoutes,fixture,mockApi,navigation,renderPage} from "@/test/utils";
import type {ImportRun,Snapshot} from "@/lib/api/types";
import type {AcquisitionSummary} from "@/lib/api/acquisition";

vi.mock("next/navigation",async()=>(await import("@/test/utils")).navigationMock());
const P="11111111-2222-4333-8444-555555555555",base=`v1/projects/${P}/repository`;
beforeEach(()=>{navigation.pathname=`/projects/${P}/repository`;navigation.search=new URLSearchParams();navigation.replace.mockReset();Element.prototype.scrollIntoView=vi.fn();vi.stubGlobal("matchMedia",vi.fn(()=>({matches:false})));});
function routes(){return {...baseRoutes(),[`GET platform/projects/${P}`]:fixture("platform_project"),[`GET ${base}/acquisition/capabilities`]:fixture("acquisition_capabilities")};}

it("requires verified repository metadata before submitting source and never guesses progress",async()=>{
 const {calls}=mockApi(routes());renderPage(<AcquisitionWorkbench projectId={P}/>);
 const url=await screen.findByLabelText("Public GitHub repository URL");
 await userEvent.type(url,"https://github.com/owner/repo");
 expect(screen.getByRole("button",{name:"Acquire verified commit"})).toBeDisabled();
 expect(calls.filter(call=>call.method==="POST")).toHaveLength(0);
 expect(screen.getByText(/File counts remain unknown/)).toBeInTheDocument();
 expect(document.querySelector('[role="progressbar"]')).toBeNull();
});

it("renders persisted worker states, inventory and coverage from actual captured API contracts",async()=>{
 const run=fixture<ImportRun>("acquisition_completed"),snapshot=fixture<Snapshot>("acquisition_snapshot");
 navigation.search=new URLSearchParams({import:run.id});
 const summary=fixture<AcquisitionSummary>("acquisition_summary");
 mockApi({...routes(),[`GET ${base}/imports/${run.id}`]:run,[`GET ${base}/snapshots/${snapshot.id}`]:snapshot,
  [`GET ${base}/snapshots/${snapshot.id}/files`]:fixture("acquisition_files"),[`GET ${base}/acquisition/summary/${run.analysis_id}`]:summary});
 renderPage(<AcquisitionWorkbench projectId={P}/>);
 expect(await screen.findByRole("heading",{name:"Source intelligence is ready"})).toBeInTheDocument();
 expect(await screen.findByRole("heading",{name:"A source map you can inspect"})).toBeInTheDocument();
 expect(screen.getByRole("link",{name:/Open source Observatory/})).toHaveAttribute("href",`/projects/${P}/understand?version=${snapshot.id}`);
 expect(screen.getAllByRole("listitem").length).toBeGreaterThanOrEqual(9);
 expect(screen.queryByRole("button",{name:"Cancel acquisition"})).not.toBeInTheDocument();
 expect(document.querySelectorAll("canvas")).toHaveLength(0);
});

it("uploads selected archive bytes with an idempotency key and follows the recorded run",async()=>{
 navigation.search=new URLSearchParams({source:"archive"});
 const pending=fixture<ImportRun>("acquisition_pending");
 const {calls}=mockApi({...routes(),[`POST ${base}/imports/archive`]:pending,[`GET ${base}/imports/${pending.id}`]:pending});
 renderPage(<AcquisitionWorkbench projectId={P}/>);
 const input=await screen.findByLabelText("Source archive");
 await userEvent.upload(input,new File(["PK source"],"selected.zip",{type:"application/zip"}));
 await userEvent.click(screen.getByRole("button",{name:/Acquire and analyze/}));
 await waitFor(()=>expect(calls.some(call=>call.method==="POST")).toBe(true));
 const upload=calls.find(call=>call.method==="POST")!;
 expect(upload.body).toBeInstanceOf(File);expect(upload.headers["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
 await waitFor(()=>expect(navigation.replace).toHaveBeenCalledWith(expect.stringContaining(`import=${pending.id}`),{scroll:false}));
});

it("keeps an API file selected before installation limits arrive and waits to submit",async()=>{
 navigation.search=new URLSearchParams({source:"api"});
 const {fn}=mockApi(routes());let finish:((response:Response)=>void)|undefined;
 const pending=new Promise<Response>(resolve=>{finish=resolve;});
 vi.stubGlobal("fetch",vi.fn((input:RequestInfo|URL,init?:RequestInit)=>String(input).endsWith("/acquisition/capabilities")?pending.then(response=>response.clone()):fn(input,init)));
 renderPage(<AcquisitionWorkbench projectId={P}/>);
 const source="openapi: 3.1.0\ninfo: {title: Selected, version: '1'}\npaths: {}";
 const file=new File([source],"contract.yaml",{type:"application/yaml"});Object.defineProperty(file,"text",{value:async()=>source});
 await userEvent.upload(await screen.findByLabelText("Choose API specification file"),file);
 expect(await screen.findByLabelText("OpenAPI or Swagger JSON / YAML")).toHaveValue(source);
 expect(screen.getByRole("button",{name:"Acquire and analyze"})).toBeDisabled();
 finish!(Response.json(fixture("acquisition_capabilities")));
 await waitFor(()=>expect(screen.getByRole("button",{name:"Acquire and analyze"})).toBeEnabled());
 expect(screen.queryByText("The API document exceeds the configured limit.")).not.toBeInTheDocument();
});
