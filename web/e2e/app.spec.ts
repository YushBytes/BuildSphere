/**
 * End-to-end: the real production build in a real browser (desktop and mobile). The identity goes through the real
 * server-side session route (development identity, explicitly allowed for this test server); BuildSphere API calls are
 * answered at the browser's /api/bs boundary with responses captured from the real backend. No backend, LLM or cloud
 * credentials are used.
 */
import { expect, type Page, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const FIXTURES = join(__dirname, "..", "src", "test", "fixtures", "api");
const fx = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8"));

const USER = "295663f1-17ba-464b-aadf-d96ffe20dbdd";
const P = "11111111-2222-4333-8444-555555555555";
const v1 = `v1/projects/${P}`;

type Route = unknown | ((body: unknown) => { status?: number; body: unknown; contentType?: string });

async function api(page: Page, routes: Record<string, Route>) {
  const posted: { path: string; body: unknown }[] = [];
  await page.route("**/api/bs/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.replace(/^\/api\/bs\//, "");
    const key = [`${req.method()} ${path}${url.search}`, `${req.method()} ${path}`].find((k) => k in routes);
    const body = req.postData() ? req.headers()["content-type"]?.includes("application/json")
      ? JSON.parse(req.postData() as string)
      : {bytes:req.postDataBuffer()?.length,contentType:req.headers()["content-type"]} : undefined;
    if (req.method() !== "GET") posted.push({ path, body });
    if (!key) return route.fulfill({ status: 404, json: { code: "not_mocked", detail: `${req.method()} ${path}` } });
    const handler = routes[key];
    if (typeof handler === "function") {
      const r = (handler as (b: unknown) => { status?: number; body: unknown; contentType?: string })(body);
      return typeof r.body === "string"
        ? route.fulfill({ status: r.status ?? 200, body: r.body, contentType: r.contentType ?? "text/plain" })
        : route.fulfill({ status: r.status ?? 200, json: r.body });
    }
    return route.fulfill({ json: handler });
  });
  return posted;
}

const org = () => fx("platform_organizations")[0].organization.id as string;
const project = () => ({ ...fx("platform_project"), id: P, name: "Gym Booking" });

function understandingRoutes(): Record<string, Route> {
  const view = fx("understanding");
  const root = `${v1}/repository/snapshots/${view.version_id}/analyses/${view.analysis_id}`;
  const routes: Record<string, Route> = {
    [`GET ${v1}/repository/snapshots`]: fx("understanding_snapshots"),
    [`GET ${v1}/repository/snapshots/${view.version_id}/context`]: { ...fx("understanding_context"), project_name: "Gym Booking" },
    [`GET ${root}/understanding`]: view,
    [`GET ${root}/semantic`]: fx("understanding_semantic"),
    [`GET ${root}/understanding/check`]: fx("understanding_check"),
    [`POST ${root}/understanding/check`]: fx("understanding_check_answer"),
    [`GET ${v1}/repository/local-ai`]: { available: false, model: "qwen3.5:4b" },
  };
  const navigation = fx("understanding_navigation");
  for (const [key, scene] of Object.entries(navigation.scenes)) {
    const [focus, include_context] = key.split(":");
    routes[`GET ${root}/semantic?${new URLSearchParams({ focus: focus!, include_context: include_context! })}`] = scene;
  }
  for (const proof of navigation.proofs) {
    const url = `${root}/evidence/${proof.symbol_id}${proof.line ? `?start_line=${proof.line}` : ""}`;
    routes[`GET ${url}`] = () => ({ status: proof.status, body: proof.body });
  }
  return routes;
}

function xrayRoutes():Record<string,Route>{
  const a=fx("repo_analyses").items[0],g=fx("graph");
  const root=`${v1}/repository/snapshots/${a.snapshot_id}/analyses/${a.id}/xray`;
  const routes:Record<string,Route>={
    [`GET ${v1}/repository/snapshots/${a.snapshot_id}`]:{...fx("repo_snapshot"),id:a.snapshot_id},
    [`GET ${root}/hierarchy`]:{version_id:a.snapshot_id,analysis_id:a.id,prefix:"",parent:"",groups:[{id:"group:app",key:"dir:app",name:"app",kind:"directory_group",prefix:"app/",files:2,bytes:100,entity_kinds:{file:2,function:3},basis:"Contract fixture derived from captured source inventory"}],relationships:[],scope_files:2,loaded_files:2,total_groups:1,stored_nodes:g.nodes.length,stored_edges:g.edges.length,omitted_aggregates:0,truncated:false},
    [`GET ${root}/entities`]:{nodes:g.nodes,edges:g.edges,total_nodes:g.nodes.length,truncated:false},
    [`GET ${root}/neighborhood`]:{nodes:g.nodes,edges:g.edges,truncated:false,cycle_witnesses:[]},
    [`GET ${v1}/repository/analyses/${a.id}/graph/path`]:{nodes:[],edges:[],truncated:false,status:"no_path_within_depth"},
    [`GET ${v1}/repository/local-ai`]:{available:false,model:"qwen3.5:4b"},
  };
  for(const node of g.nodes){
    routes[`GET ${v1}/repository/analyses/${a.id}/graph/nodes/${node.id}`]={node,neighbors:g.nodes.filter((n:{id:string})=>n.id!==node.id),edges:g.edges.filter((e:{source:string;target:string})=>e.source===node.id||e.target===node.id),truncated:false};
    if(node.path)routes[`GET ${v1}/repository/snapshots/${a.snapshot_id}/analyses/${a.id}/evidence/${node.id}`]={symbol_id:node.id,path:node.path,sha256:"contract-fixture",id:"contract-evidence",start_line:node.line_start??1,end_line:(node.line_start??1)+1,lines:["# Captured contract fixture"]};
  }
  return routes;
}

function codeRoutes():Record<string,Route>{
  const analysis=fx("repo_analyses").items[0],graph=fx("graph");
  const root=`${v1}/repository/snapshots/${analysis.snapshot_id}/analyses/${analysis.id}/code`;
  const file=graph.nodes.find((n:{kind:string;path:string})=>n.kind==='file'&&n.path==='README.md');
  return {
    [`GET ${root}/directory`]:{prefix:'',items:[{name:'README.md',path:'README.md',kind:'file',files:1}],total:1,offset:0,limit:60},
    [`GET ${root}/source`]:{path:'README.md',sha256:'a'.repeat(64),language:'markdown',category:'documentation',size_bytes:38,start_line:1,end_line:1,total_lines:1,lines:['# Isolated source-view contract fixture'],clipped_lines:[],complete:true},
    [`GET ${root}/outline`]:{items:[file],total:1,coverage:'Authored source-view contract fixture; not a production repository.'},
    [`GET ${root}/search`]:{items:[{path:'README.md',line:1,excerpt:'# Isolated source-view contract fixture'}],total:1,next_cursor:null,scanned_files:1,semantics:'Authored contract response'},
  };
}

function base(): Record<string, Route> {
  return {
    ...understandingRoutes(),
    ...xrayRoutes(),
    ...codeRoutes(),
    "GET platform/organizations": fx("platform_organizations"),
    "GET platform/users/me": fx("platform_me"),
    [`GET platform/organizations/${org()}/workspace`]: {...fx("workspace_portfolio"),items:fx("workspace_portfolio").items.map((entry:Record<string,unknown>)=>({...entry,project:project()}))},
    [`GET platform/projects/${P}/workspace`]: {...fx("workspace_project"),project:project()},
    [`POST platform/projects/${P}/visit`]: {recorded:true},
    [`GET platform/organizations/${org()}/projects`]: [project()],
    [`GET platform/projects/${P}`]: project(),
    [`GET platform/organizations/${org()}/audit-logs`]: fx("organization_audit_logs"),
    [`GET platform/projects/${P}/audit-logs`]: fx("project_audit_logs"),
    [`GET ${v1}/runs`]: fx("runs_page"),
    [`GET ${v1}/quality/runs`]: fx("quality_runs"),
    [`GET ${v1}/recovery/cases`]: fx("recovery_cases"),
    [`GET ${v1}/delivery/cases`]: fx("delivery_cases"),
    [`GET ${v1}/delivery/deployments`]: fx("delivery_deployments"),
    [`GET ${v1}/delivery/releases`]: fx("delivery_releases"),
    [`GET ${v1}/sandbox/executions`]: fx("sandbox_executions"),
    [`GET ${v1}/agent-executions`]: fx("agent_executions"),
    [`GET ${v1}/intelligence`]: fx("intelligence_overview"),
    [`GET ${v1}/repository/analyses`]: fx("repo_analyses"),
    [`GET ${v1}/repository/acquisition/capabilities`]: fx("acquisition_capabilities"),
    [`GET ${v1}/copilot/turns`]: [],
    [`GET ${v1}/decisions`]: {items:[],total:0,limit:20,offset:0},
  };
}

test.beforeEach(async ({ context, baseURL }) => {
  await context.addCookies([{ name: "bs_dev_user", value: USER, url: baseURL as string, httpOnly: true, sameSite: "Strict" }]);
});

async function openNav(page: Page) {
  const menu = page.getByRole("button", { name: "Open navigation" });
  if (await menu.isVisible()) await menu.click();
}

async function capture(page: Page, name: string) {
  const directory = process.env.BUILDSPHERE_SCREENSHOT_ROOT ?? join(__dirname, "..", "..", "docs", "frontend-rebuild", "screenshots");
  mkdirSync(directory, { recursive: true });
  await page.screenshot({ path: join(directory, `${name}-${test.info().project.name}.png`), fullPage: true });
}

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({page}).withTags(["wcag2a","wcag2aa","wcag21aa","wcag22aa"]).analyze();
  expect(results.violations).toEqual([]);
}

test("dashboard, projects and project creation", async ({ page }) => {
  const created = { ...project(), id: "22222222-2222-4333-8444-555555555555", name: "New Service" };
  const posted = await api(page, { ...base(), [`POST platform/organizations/${org()}/projects`]: created, [`GET platform/projects/${created.id}`]: created });
  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Your projects, in focus." })).toBeVisible();
  await page.getByRole("button", {name: "Hide guide",exact:true}).click();
  await page.reload();
  await expect(page.getByRole("button", {name: "Resume project guide",exact:true})).toBeVisible();
  await expectAccessible(page);
  const homeCaptureDir = process.env.BUILDSPHERE_SCREENSHOT_ROOT ?? join(__dirname, "..", "..", "docs", "buildsphere-v2", "screenshots");
  mkdirSync(homeCaptureDir, {recursive:true});
  await page.screenshot({path:join(homeCaptureDir,`home-${test.info().project.name}.png`),fullPage:true});
  await page.getByRole("link", { name: "Open operational dashboard" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByText(/Development mode: the identity is an unverified development stub|UNVERIFIED development identity/)).toBeVisible();
  await expect(page.getByRole("link", { name: /^Pending approvals/ })).toBeVisible();
  await capture(page, "dashboard");
  await openNav(page);
  await page.getByRole("link", { name: "Projects", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "My projects", level: 1 })).toBeVisible();
  await page.getByRole("link",{name:"Manage projects"}).click();
  await expect(page.getByRole("heading", { name: "Projects", level: 1 })).toBeVisible();
  await expect(page.getByRole("article").getByRole("link", {name:/Gym Booking/}).filter({has:page.getByRole("heading",{name:"Gym Booking",exact:true})})).toBeVisible();
  await page.getByRole("link", { name: "New project" }).first().click();
  await page.getByLabel(/^Name/).fill("New Service");
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${created.id}$`));
  expect(posted.find((p) => p.path.endsWith("/projects"))?.body).toEqual({ name: "New Service", description: null });
});

test("light theme and Professional navigation remain accessible", async ({page}) => {
  await page.addInitScript(() => {
    localStorage.setItem("bs.theme","light");
    localStorage.setItem("bs.experience","professional");
  });
  await api(page,base());
  await page.goto("/operations");
  await expect(page.getByRole("heading",{name:"Your projects, in focus."})).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  await openNav(page);
  await expect(page.getByRole("combobox",{name:"Experience",exact:true})).toHaveValue("professional");
  await expectAccessible(page);
});

test("project objectives and search keep the selected project in context", async ({ page }) => {
  await api(page, base());
  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Your projects, in focus." })).toBeVisible();
  const search = page.getByRole("button", { name: "Open page search (Ctrl K)" });
  await search.click();
  const dialog = page.getByRole("dialog", { name: "Search BuildSphere pages" });
  const input = dialog.getByRole("textbox", { name: "Search pages" });
  await expect(input).toBeFocused();
  await input.fill("Gym Booking");
  await expect(dialog.getByRole("button", { name: /Gym Booking.*Open project/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(search).toBeFocused();
  await openNav(page);
  const projectTools = page.getByRole("region", { name: "Project tools" });
  await projectTools.getByText("Run & test", { exact: true }).click();
  const preview = projectTools.getByRole("link", { name: "Deployment Preview", exact: true });
  await expect(preview).toBeVisible();
  await expect(preview).toHaveAttribute("href", /\/projects\/[0-9a-f-]+\/preview$/);
});

test("public source trace follows real sample calls without requiring graphics", async ({ page, context }) => {
  await context.clearCookies();
  await api(page, base());
  await page.goto("/welcome");
  await expect(page.getByRole("heading", { name: /You built it.*Now understand it/ })).toBeVisible();
  await page.getByRole("slider").press("ArrowRight");
  await expect(page.getByText(/Delivery 8 · Total 28/)).toBeVisible();
  const calls = page.getByRole("list", { name: "Calls in the sample source" });
  await calls.getByRole("button", { name: "shipping_fee", exact: true }).click();
  await expect(page.getByRole("button", { name: "shipping_fee", exact: true, pressed: true })).toBeVisible();
  await expect(page.getByText("shipping/quote.py", { exact: true })).toBeVisible();
  await expect(page.getByText("No outgoing calls in this sample map.")).toBeVisible();
  await expectAccessible(page);
  if (process.env.BUILDSPHERE_SCREENSHOT_ROOT) {
    await capture(page, "public-source-trace");
    if (test.info().project.name === "desktop") {
      await page.setViewportSize({ width: 820, height: 1000 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(820);
      await capture(page, "public-source-trace-tablet");
    }
  }
});

test("first-time development onboarding continues to a project goal",async ({page,context}) => {
  await context.clearCookies();
  const posted=await api(page,{...base(),"POST platform/users":{...fx("platform_me"),id:USER,name:"New Engineer",email:"new@example.com"}});
  await page.goto("/onboarding");
  await page.getByRole("textbox",{name:"Name",exact:true}).fill("New Engineer");
  await page.getByRole("textbox",{name:"Email",exact:true}).fill("new@example.com");
  await page.getByRole("button",{name:"Create and continue",exact:true}).click();
  await expect(page.getByRole("heading",{name:"My projects",exact:true})).toBeVisible();
  await page.getByRole("link",{name:"Operations",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Your projects, in focus.",exact:true})).toBeVisible();
  await page.getByRole("radio",{name:"Understand existing code",exact:true}).check();
  await expect(page.getByRole("link",{name:"Explore your architecture",exact:true})).toBeVisible();
  expect(posted[0]?.body).toEqual({email:"new@example.com",name:"New Engineer"});
  await expectAccessible(page);
});

test("configured sign-in remains accessible in both themes without development identity",async ({page})=>{
  await page.route("**/api/session",route=>route.fulfill({json:{mode:"oidc",development:false,productionOverride:false,userId:null,apiConfigured:true,reason:"Not signed in."}}));
  await page.route("**/api/auth/options",route=>route.fulfill({json:{configured:true,registration:true,methods:["github","google","email"]}}));
  await page.goto("/onboarding");
  for(const theme of ["dark","light"]){
    await page.evaluate(value=>localStorage.setItem("bs.theme",value),theme);
    await page.reload();
    const signIn=page.getByRole("link",{name:"Continue with GitHub",exact:true});
    await expect(signIn).toHaveAttribute("href","/api/auth/login?return_to=%2Fonboarding&provider=github");
    await expect(page.locator("html")).toHaveAttribute("data-theme",theme);
    await expect(page.getByRole("button",{name:"Create and continue",exact:true})).not.toBeVisible();
    await expectAccessible(page);
  }
});

test("entry motion preserves contrast throughout both themes",async ({page},testInfo)=>{
  await page.route("**/api/session",route=>route.fulfill({json:{mode:"oidc",development:false,productionOverride:false,userId:null,apiConfigured:true,reason:"Not signed in."}}));
  await page.route("**/api/auth/options",route=>route.fulfill({json:{configured:true,registration:true,methods:["github","google","email"]}}));
  await page.goto("/onboarding");
  for(const reducedMotion of ["no-preference","reduce"] as const){
    await page.emulateMedia({reducedMotion});
    for(const theme of ["dark","light"]){
      await page.evaluate(value=>localStorage.setItem("bs.theme",value),theme);
      await page.reload();
      await expect(page.getByRole("link",{name:"Continue with GitHub",exact:true})).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme",theme);
      const story=page.locator("[data-entry-motion]");
      const transforms:string[]=[];
      for(const progress of reducedMotion==="reduce" ? [1] : [.15,.5,.85]){
        const state=await story.evaluate((element,position)=>{
          const animations=element.getAnimations();
          for(const animation of animations){
            animation.pause();
            const duration=animation.effect?.getTiming().duration;
            if(typeof duration==="number") animation.currentTime=duration*position;
          }
          return {animations:animations.length,transform:getComputedStyle(element).transform};
        },progress);
        if(reducedMotion==="no-preference") expect(state.animations).toBeGreaterThan(0);
        transforms.push(state.transform);
        await expectAccessible(page);
      }
      if(reducedMotion==="no-preference"){
        expect(new Set(transforms).size).toBeGreaterThan(1);
        await page.screenshot({path:testInfo.outputPath(`entry-${theme}.png`),fullPage:true});
      }
    }
  }
});

test("observatory preserves scoped source access when WebGL is unavailable", async ({page}) => {
  const version = "11111111-1111-4111-8111-111111111111";
  const analysis = "22222222-2222-4222-8222-222222222222";
  const node = "333333333333333333333333";
  const scope = `${v1}/repository/snapshots/${version}`;
  const path = `${scope}/analyses/${analysis}`;
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      configurable: true,
      value(this: HTMLCanvasElement, name: string, options: unknown) {
        return name.startsWith("webgl") ? null : Reflect.apply(original, this, [name, options]);
      },
    });
  });
  await api(page, {
    ...base(),
    [`GET ${v1}/repository/snapshots`]: {items:[{id:version,ref:null,commit_sha:null,manifest_sha256:"a".repeat(64)}]},
    [`GET ${scope}/context`]: {
      project_name:"Gym Booking",objective:"Read declarations.",
      version:{version_id:version,analysis_id:analysis,analysis_status:"ready",analyzer_version:"fixture"},
      capabilities:{semantic_graph:true,source:true},
    },
    [`GET ${path}/understanding`]: {
      schema_version:1, version_id:version, analysis_id:analysis, analyzer_version:"fixture", source_type:"archive",
      source_scope:"Controlled static source fixture; runtime behavior unknown.", counts:{graph_nodes:1,graph_edges:0,files:1},
      coverage:{by_support:{full:1}}, unknowns:["Runtime behavior is unknown."], excerpt:false,
      topics:[{id:"overview", title:"What this project does",category:"overview",basis:"controlled source declaration",
        description:"The source declares booking; its wider product purpose is unknown.",
        evidence:[{symbol_id:node,path:"booking.py",line:7}],steps:[],details:{},limitations:"Static source only."}],
    },
    [`GET ${path}/semantic`]: {
      version_id:version,analysis_id:analysis,truncated:false,
      entities:[{id:node,name:"booking",kind:"function",path:"booking.py"}],relationships:[],
    },
    [`GET ${path}/evidence/${node}`]: {
      id:"fixture",symbol_id:node,path:"booking.py",sha256:"b".repeat(64),start_line:7,end_line:8,
      lines:["def booking():","    return True"],
    },
    [`GET ${v1}/repository/local-ai`]: {available:false,model:"qwen3.5:4b"},
  });
  await page.goto(`/projects/${P}/understand`);
  await expect(page.getByText("3D is unavailable. Explore the same source entities below.")).toBeVisible();
  await expect(page.getByRole("button",{name:"booking function"})).toHaveAttribute("aria-pressed","true");
  await expect(page.getByRole("region",{name:"Source excerpt"})).toContainText("return True");
  await expect(page.getByRole("button",{name:"Explain with local AI"})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Find saved explanation"})).toBeVisible();
  await expectAccessible(page);
});

test("laptop and tablet layouts preserve readable workspace controls",async ({page,isMobile}) => {
  test.skip(isMobile,"Desktop profile checks intermediate viewport sizes; mobile has its own full suite.");
  await api(page,base());
  for(const [width,height,label] of [[1024,768,"laptop"],[768,1024,"tablet"]] as const) {
    await page.setViewportSize({width,height});
    await page.goto("/operations");
    await expect(page.getByRole("heading",{name:"Your projects, in focus.",exact:true})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
    if (label === "tablet") {
      const toggle = page.getByRole("button", { name: "Open navigation" });
      await toggle.click();
      await expect(page.getByRole("dialog", { name: "Primary" })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(toggle).toBeFocused();
    }
    await expectAccessible(page);
    await capture(page,`home-${label}`);
  }
});

test("product tour explains supported actions and remembers completion",async ({page}) => {
  await api(page,base());
  await page.goto("/operations");
  await page.getByRole("button",{name:"Take a product tour",exact:true}).click();
  const tour=page.getByRole("dialog",{name:"Start with your goal",exact:true});
  await expect(tour.getByRole("button",{name:"Previous tour step",exact:true})).toBeDisabled();
  await tour.getByRole("button",{name:"Next tour step",exact:true}).click();
  await expect(page.getByRole("dialog",{name:"Import code for evidence",exact:true}).getByRole("link",{name:"Open repository imports",exact:true})).toHaveAttribute("href",`/projects/${P}/repository`);
  for(let step=0;step<5;step++) await page.getByRole("dialog").getByRole("button",{name:"Next tour step",exact:true}).click();
  await expectAccessible(page);
  await page.getByRole("dialog").getByRole("button",{name:"Finish tour",exact:true}).click();
  await page.reload();
  await expect(page.getByRole("button",{name:"Revisit product tour",exact:true})).toBeVisible();
});

test("home keeps saved conversation behind a disclosure and submits suggested questions once",async ({page,isMobile}) => {
  let turns=[{id:"previous-turn",question:"An earlier private question.",answer:"An earlier answer.",status:"complete",provider:"recording",context:{project:"Gym Booking",page:"home"},created_at:"2026-12-09T00:00:00Z"}];
  const posted=await api(page,{...base(),
    [`GET ${v1}/copilot/turns`]:()=>({body:turns}),
    [`POST ${v1}/copilot/turns`]:(body:unknown)=>{const input=body as {question:string};const turn={...turns[0]!,id:"new-turn",question:input.question,answer:"# Supported explanation\n\nA source-grounded response."};turns=[...turns,turn];return {body:turn};},
  });
  await page.goto("/operations");
  if(isMobile){const target=await page.getByRole("button",{name:"Account menu",exact:true}).boundingBox();expect(target?.width).toBeGreaterThanOrEqual(44);expect(target?.height).toBeGreaterThanOrEqual(44);}
  await page.getByRole("button",{name:"Project guide",exact:true}).click();
  await expect(page.getByText("Ask about this project",{exact:true})).toBeVisible();
  await expect(page.getByText("An earlier private question.",{exact:true})).not.toBeVisible();
  await page.getByRole("button",{name:"Where should I start reading the code?",exact:true}).click();
  const prompt=page.getByRole("textbox",{name:"Question for project Copilot",exact:true});
  await expect(prompt).toBeFocused();
  await expect(prompt).toHaveValue("Where should I start reading the code?");
  await prompt.press("Control+Enter");
  await expect(page.getByText("A source-grounded response.",{exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Supported explanation",level:3,exact:true})).toBeVisible();
  expect(posted).toHaveLength(1);
  expect(posted[0]?.body).toMatchObject({question:"Where should I start reading the code?",page:"home",use_project_memory:false});
  await expectAccessible(page);
});

test("home evidence uses real analysis counts and handles an unanalysed project",async ({page})=>{
  let ready=true;
  await api(page,{...base(),[`GET ${v1}/repository/analyses`]:()=>({body:ready ? fx("repo_analyses") : {items:[]}})});
  await page.goto("/operations");
  await page.getByText("Inspect project evidence",{exact:true}).click();
  const evidence=page.locator(".bs-evidence");
  await expect(evidence.getByText("88",{exact:true})).toBeVisible();
  await expect(evidence.getByRole("link",{name:"Open Project X-Ray",exact:true})).toHaveAttribute("href",new RegExp(fx("repo_analyses").items[0].id));
  ready=false;
  await page.reload();
  await page.getByText("Inspect project evidence",{exact:true}).click();
  await expect(evidence.getByRole("link",{name:"Import your source",exact:true})).toHaveAttribute("href",`/projects/${P}/repository`);
  await expect(evidence.getByText("88",{exact:true})).not.toBeVisible();
  await expectAccessible(page);
});

test("personal Copilot memory can be excluded and cleared with confirmation",async ({page}) => {
  let turns=[{id:"saved-turn",question:"A private project question.",answer:"A saved answer.",status:"complete",provider:"recording",context:{project:"Gym Booking",page:"home"},created_at:"2026-12-09T00:00:00Z"}];
  const posted=await api(page,{
    ...base(),
    [`GET ${v1}/copilot/turns`]:() => ({body:turns}),
    [`DELETE ${v1}/copilot/turns`]:() => {turns=[];return {status:204,body:""};},
  });
  await page.goto("/operations");
  await page.getByRole("button",{name:"Project guide",exact:true}).click();
  await page.getByRole("checkbox",{name:"Include recent conversation",exact:true}).uncheck();
  await page.reload();
  await page.getByRole("button",{name:"Project guide",exact:true}).click();
  await expect(page.getByRole("checkbox",{name:"Include recent conversation",exact:true})).not.toBeChecked();
  await page.getByText(/^Conversation history/).click();
  await expect(page.getByText("A private project question.",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Clear conversation",exact:true}).click();
  const confirmation=page.getByRole("dialog",{name:"Clear your project conversation?",exact:true});
  await expect(confirmation).toBeVisible();
  expect(posted).toHaveLength(0);
  await confirmation.getByRole("button",{name:"Clear conversation",exact:true}).click();
  await expect(confirmation).not.toBeVisible();
  await expect(page.getByText("A private project question.",{exact:true})).not.toBeVisible();
  expect(posted).toHaveLength(1);
  await expectAccessible(page);
});

test("private Copilot stream reconnects to the current checked response",async ({page}) => {
  const id="33333333-2222-4333-8444-555555555555";
  const first="A checked paragraph from the project evidence.";
  const final="The final paragraph identifies the remaining evidence.";
  let turn={id,question:"Explain the project evidence.",answer:null as string|null,status:"pending",provider:"recording",context:{project:"Gym Booking",page:"home"},created_at:"2026-12-09T00:00:00Z"};
  let connections=0;
  await api(page,{
    ...base(),
    [`GET ${v1}/copilot/turns`]:() => ({body:[turn]}),
    [`GET ${v1}/copilot/turns/${id}/events`]:() => {
      connections++;
      turn={...turn,answer:connections === 1 ? first : `${first}\n\n${final}`,status:connections === 1 ? "pending" : "complete"};
      const snapshot={id,status:turn.status,answer:turn.answer};
      return {body:`id: 1\nevent: TURN\ndata: ${JSON.stringify(snapshot)}\n\n${connections > 1 ? 'event: STREAM_END\ndata: {"status":"complete"}\n\n' : ""}`,contentType:"text/event-stream"};
    },
  });
  await page.goto("/operations");
  await page.getByRole("button",{name:"Project guide",exact:true}).click();
  await expect(page.getByText(first,{exact:true})).toBeVisible();
  await expect(page.getByText(final,{exact:true})).toBeVisible({timeout:10000});
  expect(connections).toBeGreaterThanOrEqual(2);
  await expect(page.getByRole("button",{name:"Cancel response",exact:true})).not.toBeVisible();
  await expectAccessible(page);
});

test("Copilot contextual review action waits for explicit scope confirmation",async ({page}) => {
  const analysis=fx("repo_analyses").items[0];
  const run=fx("project_review_run");
  const posted=await api(page,{
    ...base(),
    [`GET ${v1}/copilot/turns`]:[{id:"answer",question:"Explain the architecture.",answer:"The selected analysis contains recorded architecture evidence.",status:"complete",provider:"recording",context:{project:"Gym Booking",page:"home",analysis_id:analysis.id},created_at:"2026-12-09T00:00:00Z"}],
    [`POST ${v1}/review-runs`]:run,
  });
  await page.goto("/operations");
  await page.getByRole("button",{name:"Project guide",exact:true}).click();
  await page.getByText(/^Conversation history/).click();
  await page.getByRole("button",{name:"Review this analysis",exact:true}).click();
  const confirmation=page.getByRole("dialog",{name:"Start an evidence review?",exact:true});
  await expect(confirmation.getByRole("link",{name:"Inspect the exact analysis"})).toHaveAttribute("href",new RegExp(analysis.id));
  expect(posted).toHaveLength(0);
  await confirmation.getByRole("button",{name:"Cancel",exact:true}).click();
  expect(posted).toHaveLength(0);
  await page.getByRole("button",{name:"Review this analysis",exact:true}).click();
  await confirmation.getByRole("button",{name:"Start review workflow",exact:true}).click();
  await expect(page.getByRole("link",{name:"Open review workflow",exact:true})).toHaveAttribute("href",new RegExp(run.id));
  expect(posted[0]?.body).toEqual({analysis_id:analysis.id,checks:["inventory","structure","risks"]});
  await expectAccessible(page);
});

test("home attaches a repository ZIP and follows pending import progress",async ({page}) => {
  const imports=fx("repo_imports");
  const initial=Array.isArray(imports) ? imports[0] : imports.items[0];
  const analysis=fx("repo_analyses").items[0];
  const run={...initial,status:"pending",analysis_id:null};
  let reads=0;
  const posted=await api(page,{
    ...base(),
    [`POST ${v1}/repository/imports/archive`]:run,
    [`GET ${v1}/repository/imports/${run.id}`]:() => ({body:{...run,status:++reads === 1 ? "pending" : "completed",analysis_id:analysis.id}}),
  });
  const zip=Buffer.from("UEsDBBQAAAAAAAAAIVyLyHX9IAAAACAAAAAGAAAAYXBwLnB5ZGVmIGhlbGxvKCk6CiAgICByZXR1cm4gImhlbGxvIgpQSwECFAAUAAAAAAAAACFci8h1/SAAAAAgAAAABgAAAAAAAAAAAAAAgAEAAAAAYXBwLnB5UEsFBgAAAAABAAEANAAAAEQAAAAAAA==","base64");
  await page.goto("/operations");
  await page.getByText("Attach a repository archive",{exact:true}).click();
  await page.getByLabel("Repository ZIP",{exact:true}).setInputFiles({name:"repository.zip",mimeType:"application/zip",buffer:zip});
  await page.getByRole("button",{name:"Attach and analyse archive",exact:true}).click();
  const explore=page.getByRole("link",{name:"Explore imported architecture",exact:true});
  await expect(explore).toBeVisible({timeout:10000});
  expect(reads).toBeGreaterThanOrEqual(2);
  expect(posted[0]?.body).toEqual({bytes:zip.length,contentType:"application/zip"});
  await expect(explore).toHaveAttribute("href",new RegExp(analysis.id));
  await expectAccessible(page);
});

test("engineering decisions persist shared history and preserve superseded revisions",async ({page}) => {
  type Note={id:string;title:string;decision:string;rationale:string;created_by:string;created_at:string;supersedes_id:string|null;superseded_by:string|null;analysis_id:null};
  const notes:Note[]=[];
  const posted=await api(page,{
    ...base(),
    [`GET ${v1}/decisions`]:() => ({body:{items:[...notes].reverse(),total:notes.length,limit:20,offset:0}}),
    [`POST ${v1}/decisions`]:(body:unknown) => {
      const data=body as {request_id:string;title:string;decision:string;rationale:string;supersedes_id?:string};
      const previous=notes.find(note => note.id === data.supersedes_id);
      if(previous) previous.superseded_by=data.request_id;
      const note:Note={...data,id:data.request_id,created_by:USER,created_at:"2026-12-09T00:00:00Z",supersedes_id:data.supersedes_id ?? null,superseded_by:null,analysis_id:null};
      notes.push(note);return {status:201,body:note};
    },
  });
  await page.goto(`/projects/${P}`);
  const details = page.getByText("Project details and decisions", { exact: true });
  await details.click();
  const journal=page.getByRole("region",{name:"Engineering decision journal",exact:true});
  await journal.getByRole("button",{name:"Record a decision",exact:true}).click();
  await journal.getByRole("textbox",{name:"Decision title",exact:true}).fill("Queue long-running work");
  await journal.getByRole("textbox",{name:"Decision",exact:true}).fill("Use bounded workers");
  await journal.getByRole("textbox",{name:"Rationale",exact:true}).fill("Keep requests responsive");
  await journal.getByRole("button",{name:"Save decision",exact:true}).click();
  await expect(journal.getByRole("heading",{name:"Queue long-running work",exact:true})).toBeVisible();
  await page.reload();
  await details.click();
  await journal.getByRole("button",{name:"Revise decision",exact:true}).click();
  await journal.getByRole("textbox",{name:"Decision",exact:true}).fill("Use two bounded workers");
  await journal.getByRole("button",{name:"Save decision",exact:true}).click();
  await expect(journal.getByText("Superseded",{exact:true})).toBeVisible();
  await expect(journal.getByText("Use bounded workers",{exact:true})).toBeVisible();
  await expect(journal.getByText("Use two bounded workers",{exact:true})).toBeVisible();
  expect(posted.filter(request=>request.path===`${v1}/decisions`)).toHaveLength(2);
  await expectAccessible(page);
});

test("Intelligence workflow: start a brief and review generated artifacts", async ({ page }) => {
  const run = fx("intelligence_brief_run_waiting");
  const posted = await api(page, {
    ...base(),
    [`GET ${v1}/intelligence/idea`]: fx("intelligence_idea"),
    [`POST ${v1}/intelligence/brief-runs`]: run,
    [`GET ${v1}/intelligence/brief-runs/${run.id}`]: run,
    [`GET ${v1}/intelligence/artifacts/requirements`]: fx("intelligence_artifact_requirements"),
    [`GET ${v1}/intelligence/artifacts/architecture`]: fx("intelligence_artifact_architecture"),
  });
  await page.goto(`/projects/${P}/intelligence`);
  await expect(page.getByRole("heading", { name: "BuildSphere Intelligence" })).toBeVisible();
  await page.getByRole("button", { name: "Generate Engineering Brief" }).click();
  await expect(page.getByText("Latest Engineering Brief run")).toBeVisible();
  expect(posted.some((p) => p.path.endsWith("/brief-runs"))).toBe(true);
  await page.getByRole("button", { name: /2\. Requirements/ }).click();
  await expect(page.getByText("Book a class")).toBeVisible();
  await page.getByRole("button", { name: /7\. Architecture/ }).click();
  await expect(page.getByText("Components", { exact: true })).toBeVisible();
  await capture(page, "engineering-brief");
});

test("Project Intelligence and workflow status", async ({ page }) => {
  const analyses = fx("repo_analyses");
  const a = analyses.items[0];
  const runDetail = fx("run_detail");
  // Explicit dependency fixture follows engineering_brief@1's registered definition.
  runDetail.dependencies = [
    ["requirements","clarifications"], ["clarifications","srs"], ["clarifications","feasibility"],
    ["clarifications","technology"], ["technology","architecture"], ["srs","snapshot"],
    ["feasibility","snapshot"], ["architecture","snapshot"], ["snapshot","approval"],
  ].map(([source,target]) => ({source,target,condition:target === "approval" ? "succeeded" : "completed"}));
  const selectedTask = runDetail.tasks.find((t: {key:string}) => t.key === "architecture");
  const events = fx("run_events_raw");
  await api(page, {
    ...base(),
    [`GET ${v1}/repository/analyses`]: analyses,
    [`GET ${v1}/repository/imports`]: fx("repo_imports"),
    [`GET ${v1}/repository/snapshots/${a.snapshot_id}`]: fx("repo_snapshot"),
    [`GET ${v1}/repository/analyses/${a.id}/reports/architecture`]: fx("repo_report_architecture"),
    [`GET ${v1}/runs/${runDetail.id}`]: runDetail,
    [`GET ${v1}/runs/${runDetail.id}/tasks/${selectedTask.id}`]: {...selectedTask,attempts:[],result:{components:["api","worker"]}},
    [`GET ${v1}/runs/${runDetail.id}/events?after=0`]: () => ({ body: events.body, contentType: "text/event-stream" }),
  });
  await page.goto(`/projects/${P}/repository`);
  await expect(page.getByRole("heading", { name: "Languages by source file", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "Architecture" }).click();
  await expect(page.getByText("What static analysis could not determine")).toBeVisible();
  await capture(page, "repository-analysis");
  await page.goto(`/projects/${P}/workflows/${runDetail.id}`);
  await expect(page.getByText("Event timeline")).toBeVisible();
  await expect(page.getByText("RUN_CREATED")).toBeVisible();
  const map = page.getByRole("region",{name:"Execution dependency map"});
  await expect(map).toBeVisible();
  await map.getByRole("button",{name:/^architecture/}).click();
  await expect(page.getByText("Requires: technology (completed).")).toBeVisible();
  await expect(page.getByText("Task architecture",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Zoom out execution flow"}).click();
  await expect(page.getByText("80%",{exact:true})).toBeVisible();
  await expectAccessible(page);
  await capture(page,"workflow-execution");
});

test("agent control center starts a scoped request and opens recorded evidence", async ({page}) => {
  const execution=fx("agent_execution");
  const posted=await api(page,{
    ...base(),
    "GET v1/agents":fx("agents_catalog"),
    [`POST ${v1}/agent-executions`]:execution,
    [`GET ${v1}/agent-executions/${execution.execution_id}`]:execution,
    [`GET ${v1}/agent-executions/${execution.execution_id}/actions`]:fx("agent_actions"),
    [`GET ${v1}/agent-executions/${execution.execution_id}/approvals`]:fx("agent_approvals"),
  });
  await page.goto(`/projects/${P}/agents`);
  await page.getByLabel("Choose an agent").selectOption("release_analyst");
  const evidence=page.getByRole("combobox",{name:"Delivery case",exact:true});
  await expect(evidence.locator("option")).toHaveCount(fx("delivery_cases").items.length+1);
  const caseId=fx("delivery_cases").items[0].id;
  await evidence.selectOption(caseId);
  await page.getByLabel("Focus",{exact:true}).fill("Review the recorded release risks.");
  const request=page.waitForRequest(r => r.method() === "POST" && r.url().endsWith("/agent-executions"));
  await page.getByRole("button",{name:"Start agent",exact:true}).click();
  expect((await request).headers()["idempotency-key"]).toMatch(/^[\da-f-]{36}$/);
  await expect(page).toHaveURL(new RegExp(`/agents/${execution.execution_id}$`));
  expect(posted.find(p => p.path.endsWith("/agent-executions"))?.body).toEqual({agent_id:"release_analyst",version:1,input:{case_id:caseId,focus:"Review the recorded release risks."}});
  await expect(page.getByText("Execution has ended.",{exact:false})).toBeVisible();
  await page.getByText("Input and result",{exact:true}).first().click();
  await expect(page.getByLabel("Tool result",{exact:true}).first()).toBeVisible();
  await expectAccessible(page);
  await capture(page,"agent-control-center");
});

test("review workflow builder persists its selection and submits the exact scope",async ({page}) => {
  const analysis=fx("repo_analyses").items[0];
  const run=fx("project_review_run");
  const task=fx("project_review_task");
  const posted=await api(page,{
    ...base(),
    [`POST ${v1}/review-runs`]:run,
    [`GET ${v1}/runs/${run.id}`]:run,
    [`GET ${v1}/runs/${run.id}/tasks/${task.id}`]:task,
    [`GET ${v1}/runs/${run.id}/events?after=0`]:() => ({body:fx("run_events_raw").body,contentType:"text/event-stream"}),
  });
  await page.goto(`/projects/${P}/workflows`);
  await page.getByRole("checkbox",{name:"Static risk review",exact:true}).uncheck();
  await page.reload();
  await expect(page.getByRole("checkbox",{name:"Static risk review",exact:true})).not.toBeChecked();
  await expect(page.getByText("2 independent checks",{exact:true})).toBeVisible();
  await expectAccessible(page);
  await capture(page,"review-workflow-builder");
  await page.getByRole("button",{name:"Start review workflow",exact:true}).click();
  await expect(page).toHaveURL(new RegExp(`/workflows/${run.id}$`));
  expect(posted.find(p => p.path.endsWith("/review-runs"))?.body).toEqual({analysis_id:analysis.id,checks:["inventory","structure"]});
  await expect(page.getByRole("heading",{name:"Review report",exact:true})).toBeVisible();
  await expect(page.getByLabel("inventory review evidence",{exact:true})).toContainText('"files": 476');
  await expect(page.getByRole("link",{name:"Download verified report"})).toHaveAttribute("href",new RegExp(task.result.artifact_id));
  await expectAccessible(page);
  await capture(page,"review-workflow-report");
});

test("Project X-Ray has exactly three primary modes and an accessible source alternative", async ({ page }) => {
  await api(page,base());
  await page.goto(`/projects/${P}/xray`);
  const modes=page.getByRole("navigation",{name:"Primary X-Ray modes"});
  await expect(modes.getByRole("button")).toHaveCount(3);
  await expect(modes.getByRole("button",{name:/Architecture/})).toHaveAttribute("aria-pressed","true");
  await page.getByRole("button",{name:"Accessible list",exact:true}).click();
  await expect(page.getByRole("button",{name:/app:.*derived group/}).first()).toBeVisible();
  await page.getByRole("button",{name:"Individual entities",exact:true}).click();
  const node=fx("graph").nodes.find((n:{kind:string})=>n.kind==="file");
  await page.getByRole("button",{name:new RegExp(node.name.replace(/[.*+?^${}()|[\]\\]/g,"\\$&"))}).first().click();
  await expect(page).toHaveURL(new RegExp(`node=${node.id}`));
  await expect(page.getByRole("heading",{name:"Evidence inspector",exact:true})).toBeVisible();
  await expect(page.getByText("Local AI is unavailable. Source inspection is still available.",{exact:false})).toBeVisible();
  await page.getByLabel("Quality",{exact:true}).selectOption("compatibility");
  await page.getByRole("button",{name:"Spatial view",exact:true}).click();
  await expect(page.getByTestId("observatory-canvas")).toBeVisible();
  await expect.poll(()=>page.getByTestId("observatory-canvas").getAttribute("data-frustum-nodes").then(Number)).toBeGreaterThan(0);
  await page.getByRole("button",{name:"Frame entire scene",exact:true}).click();
  await page.getByRole("button",{name:"Focus selected entity",exact:true}).click();
  const widthBefore=(await page.getByTestId("observatory-canvas").boundingBox())!.width;
  await page.getByRole("button",{name:"Focus canvas",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Evidence inspector",exact:true})).toBeHidden();
  await page.getByTestId("observatory-canvas").scrollIntoViewIfNeeded();
  await expect(page.locator("[data-dev-identity-banner]")).toBeInViewport();
  expect((await page.getByTestId("observatory-canvas").boundingBox())!.width).toBeGreaterThanOrEqual(widthBefore);
  await page.getByRole("button",{name:"Show source panels",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Evidence inspector",exact:true})).toBeVisible();
  if(await page.evaluate(()=>document.fullscreenEnabled)){
    await page.getByRole("button",{name:"Fullscreen",exact:true}).click();
    await expect.poll(()=>page.evaluate(()=>!!document.fullscreenElement)).toBe(true);
    await expect(page.getByText(/UNVERIFIED development identity/)).toBeVisible();
    await page.evaluate(()=>document.exitFullscreen());
  }
  await expectAccessible(page);
  await capture(page,"phase07-xray-evidence");
});

test("X-Ray cold loading never poisons the overview camera",async({page})=>{
  await api(page,base());
  let release=()=>{};
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/bs/**/xray/**",async route=>{await pending;await route.fallback();});
  await page.goto(`/projects/${P}/xray`);
  const canvas=page.getByTestId("observatory-canvas");
  await expect(canvas).toBeVisible();
  await expect.poll(()=>canvas.getAttribute("data-draw-calls").then(Number)).toBeGreaterThan(0);
  expect(Number(await canvas.getAttribute("data-drawn-nodes"))).toBe(0);
  release();
  await expect.poll(()=>canvas.getAttribute("data-frustum-nodes").then(Number)).toBeGreaterThan(0);
  await expect(page.getByText(/files grouped into/)).toBeVisible();
});

test("X-Ray search, scoped queries and selection history preserve analysis identity",async ({page})=>{
  await api(page,base());
  const analysis=fx("repo_analyses").items[0];
  await page.goto(`/projects/${P}/xray?analysis=${analysis.id}`);
  await page.getByRole("textbox",{name:"Search source entities",exact:true}).fill("README");
  const searched=page.waitForRequest(r=>new URL(r.url()).searchParams.get("search")==="README");
  await page.getByRole("button",{name:"Find",exact:true}).click();await searched;
  await page.getByRole("button",{name:"Overview",exact:true}).click();
  const scoped=page.waitForRequest(r=>new URL(r.url()).searchParams.get("prefix")==="app/");
  await page.getByRole("button",{name:"app 2 source files",exact:true}).click();await scoped;
  await expect(page.getByRole("navigation",{name:"Source scope"})).toContainText("/ app");
  await page.getByRole("button",{name:"Individual entities",exact:true}).click();
  await page.getByRole("button",{name:"Accessible list",exact:true}).click();
  const files=fx("graph").nodes.filter((n:{kind:string})=>n.kind==="file").slice(0,2);
  for(const n of files)await page.getByRole("button",{name:new RegExp(`^${n.name}`)}).first().click();
  await page.getByRole("button",{name:"Previous selection",exact:true}).click();
  await expect(page).toHaveURL(new RegExp(`node=${files[0].id}`));
  await expect(page).toHaveURL(new RegExp(`analysis=${analysis.id}`));
});

test("large repositories begin with derived boundaries and honest bounded coverage",async ({page})=>{
  const routes=base(),a=fx("repo_analyses").items[0];
  const root=`${v1}/repository/snapshots/${a.snapshot_id}/analyses/${a.id}/xray`;
  routes[`GET ${root}/hierarchy`]={...(routes[`GET ${root}/hierarchy`] as object),stored_nodes:3805,stored_edges:9000};
  await api(page,routes);await page.goto(`/projects/${P}/xray`);
  await expect(page.getByText(/files grouped into/)).toBeVisible();
  await expect(page.getByText(/Derived directory boundaries/)).toBeVisible();
  await page.getByText("Source coverage and rendering measurements",{exact:true}).click();
  await expect(page.getByText(/3805 stored nodes; 9000 stored relationships/)).toBeVisible();
  await expectAccessible(page);
});

test("earlier learning tools preserve progress for the selected repository version", async ({page}) => {
  const analyses = fx("repo_analyses");
  const analysis = analyses.items[0];
  await api(page, {
    ...base(),
    [`GET ${v1}/repository/analyses`]: analyses,
    [`GET ${v1}/repository/analyses/${analysis.id}/graph`]: fx("graph"),
    [`GET ${v1}/copilot/turns`]: [],
  });
  await page.goto(`/projects/${P}/learn`);
  await expect(page.getByRole("heading",{name:"Learn your project",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Earlier learning and presentation tools",exact:true}).click();
  const legacy=page.getByRole("region",{name:"Earlier learning tools",exact:true});
  await legacy.getByRole("button",{name:"Mark reviewed",exact:true}).click();
  await page.reload();
  await page.getByRole("button",{name:"Earlier learning and presentation tools",exact:true}).click();
  await expect(legacy.getByRole("button",{name:"Mark unread",exact:true})).toBeVisible();
  await expectAccessible(page);
  const learningCaptureDir = process.env.BUILDSPHERE_SCREENSHOT_ROOT ?? join(__dirname, "..", "..", "docs", "buildsphere-v2", "screenshots");
  mkdirSync(learningCaptureDir, {recursive:true});
  await page.screenshot({path:join(learningCaptureDir,`learning-${test.info().project.name}.png`),fullPage:true});
  await expect(page.getByRole("link",{name:"Explore dependencies",exact:true})).toHaveAttribute("href", /analysis=/);
  await page.getByRole("button",{name:"Present project",exact:true}).click();
  const presentation=page.getByRole("dialog",{name:"Project presentation",exact:true});
  await expect(presentation.getByRole("heading",{name:"Project architecture",exact:true})).toBeVisible();
  await presentation.getByRole("button",{name:"Next slide",exact:true}).click();
  await expect(presentation.getByRole("status")).toContainText("Slide 2");
  const download=page.waitForEvent("download");
  await presentation.getByRole("button",{name:"Download speaker notes"}).click();
  expect((await download).suggestedFilename()).toBe(`project-presentation-${analysis.id}.md`);
  await expectAccessible(page);
  await capture(page,"project-presentation");
  await presentation.getByRole("button",{name:"Close presentation"}).click();
  await expect(presentation).not.toBeVisible();
});

test("snapshot comparison uses the selected immutable revisions", async ({ page }) => {
  const analyses = fx("repo_analyses");
  const analysis = analyses.items[0];
  const snapshot = fx("repo_snapshot");
  const newer = {...snapshot,id:"22222222-3333-4444-8555-666666666666"};
  await api(page, {
    ...base(),
    [`GET ${v1}/repository/analyses`]: analyses,
    [`GET ${v1}/repository/analyses/${analysis.id}/graph`]: fx("graph"),
    [`GET ${v1}/repository/snapshots`]: {items:[snapshot,newer],total:2,limit:50,offset:0},
    [`GET ${v1}/repository/comparison`]: {items:[{path:"README.md",change:"modified",before_sha256:"a".repeat(64),after_sha256:"b".repeat(64)}],counts:{modified:1},total:1,limit:50,offset:0,note:"Isolated two-snapshot comparison contract."},
    [`GET ${v1}/repository/relationship-comparison`]: {items:[{edge_id:"changed-edge",kind:"IMPORTS",source_id:"source-node",target_id:"target-node",source_name:"README.md",source_path:"README.md",target_name:"app/main.py",target_path:"app/main.py",analysis_id:analysis.id,change:"added"}],counts:{added:1},total:1,limit:50,offset:0,analyzer_version:"pi-1.0",note:"Static extracted relationship comparison fixture."},
    [`GET ${v1}/repository/snapshots/${snapshot.id}/source`]: {path:"README.md",sha256:"a".repeat(64),language:"markdown",start_line:1,total_lines:2,lines:["# Before","Shared text"]},
    [`GET ${v1}/repository/snapshots/${newer.id}/source`]: {path:"README.md",sha256:"b".repeat(64),language:"markdown",start_line:1,total_lines:2,lines:["# After","Shared text"]},
  });
  await page.goto(`/projects/${P}/xray`);
  await page.getByText("Compare repository snapshots", {exact:true}).click();
  await page.getByRole("combobox", {name: "Before", exact:true}).selectOption(snapshot.id);
  await page.getByRole("combobox", {name: "After", exact:true}).selectOption(newer.id);
  await expect(page.getByText("Isolated two-snapshot comparison contract.")).toBeVisible();
  await page.getByRole("button",{name:"Explore these changes in 3D",exact:true}).click();
  await expect(page.getByLabel("Interactive project architecture scene. Use the graph or node table for keyboard selection.")).toBeVisible();
  await page.getByRole("button",{name:"README.md",exact:true}).click();
  const diff=page.getByLabel("Diff of README.md",{exact:true});
  await expect(diff).toContainText("-# Before");
  await expect(diff).toContainText("+# After");
  await expect(diff).toContainText(" Shared text");
  await expect(page.getByRole("button",{name:"Next before lines",exact:true})).toBeDisabled();
  await page.getByRole("button",{name:"Compare extracted relationships",exact:true}).click();
  const relationships=page.getByRole("region",{name:"Architecture relationship changes",exact:true});
  await expect(relationships.getByText("IMPORTS",{exact:true})).toBeVisible();
  await expect(relationships.getByRole("link",{name:"app/main.py",exact:true})).toHaveAttribute("href",new RegExp(`analysis=${analysis.id}&node=target-node`));
  await expectAccessible(page);
});

test("added source avoids an absent snapshot request and withheld source stays unavailable", async ({page}) => {
  const snapshot=fx("repo_snapshot"),newer={...snapshot,id:"22222222-3333-4444-8555-666666666666"};
  let absentRequests=0;
  await api(page,{
    ...base(),
    [`GET ${v1}/repository/analyses/${fx("repo_analyses").items[0].id}/graph`]:fx("graph"),
    [`GET ${v1}/repository/snapshots`]:{items:[snapshot,newer],total:2,limit:50,offset:0},
    [`GET ${v1}/repository/comparison`]:{items:[{path:"new.py",change:"added",before_sha256:null,after_sha256:null}],counts:{added:1},total:1,limit:50,offset:0,note:"Source availability contract"},
    [`GET ${v1}/repository/snapshots/${snapshot.id}/source`]:() => {absentRequests++;return {status:404,body:{detail:"Absent"}};},
    [`GET ${v1}/repository/snapshots/${newer.id}/source`]:() => ({status:409,body:{detail:"Source withheld because it may contain credentials"}}),
  });
  await page.goto(`/projects/${P}/code`);
  await page.getByRole("button",{name:"Compare repository snapshots",exact:true}).click();
  await page.getByRole("combobox",{name:"Before",exact:true}).selectOption(snapshot.id);
  await page.getByRole("combobox",{name:"After",exact:true}).selectOption(newer.id);
  await page.getByRole("button",{name:"new.py",exact:true}).click();
  await expect(page.getByText("Before · File absent in this snapshot",{exact:true})).toBeVisible();
  await expect(page.getByText("Comparison unavailable.",{exact:false})).toBeVisible();
  await expect(page.getByLabel("Diff of new.py",{exact:true})).toHaveCount(0);
  expect(absentRequests).toBe(0);
});

test("code workspace opens immutable source and symbol locations", async ({ page }) => {
  const analyses = fx("repo_analyses");
  const analysis = analyses.items[0];
  const graph = fx("graph");
  const file = graph.nodes.find((node: {kind: string; path: string}) => node.kind === "file" && node.path === "README.md");
  await api(page, {
    ...base(),
    [`GET ${v1}/repository/analyses`]: analyses,
    [`GET ${v1}/repository/analyses/${analysis.id}/graph`]: graph,
    [`GET ${v1}/repository/snapshots/${analysis.snapshot_id}/files`]: {
      items: [{path: file.path, content_status: "stored"}], total: 1, limit: 50, offset: 0,
    },
    [`GET ${v1}/repository/snapshots/${analysis.snapshot_id}/source`]: {
      path: file.path, sha256: "a".repeat(64), language: "markdown",
      start_line: 1, total_lines: 1, lines: ["# Isolated source-view contract fixture"],
    },
    [`GET ${v1}/copilot/turns`]: [],
  });
  await page.goto(`/projects/${P}/code`);
  const scopedSymbols=page.waitForRequest(request => new URL(request.url()).pathname.endsWith("/code/outline") && new URL(request.url()).searchParams.get("path") === "README.md");
  await page.getByRole("treeitem", { name: "README.md", exact: true }).click();
  await scopedSymbols;
  await expect(page.getByLabel("Source of README.md")).toContainText("Isolated source-view contract fixture");
  const source = page.getByLabel("Source of README.md");
  await expect(source).toHaveAttribute("aria-readonly","true");
  const sourceBeforeTyping = await source.textContent();
  await source.focus();
  await source.press("x");
  expect(await source.textContent()).toBe(sourceBeforeTyping);
  await source.press("Control+f");
  await expect(page.getByRole("textbox",{name:"Find",exact:true})).toBeVisible();
  await page.getByRole("textbox",{name:"Find",exact:true}).fill("source");
  await page.keyboard.press("Escape");
  await expectAccessible(page);
  await expect(page.getByRole("link", {name: "Explore dependencies"}).first()).toHaveAttribute("href", /xray\?analysis=/);
});

test("write-only project secrets can be stored without displaying their value", async ({ page }) => {
  const secretValue = "DO_NOT_RENDER_SECRET_TEST_VALUE";
  const created = {
    id: "33333333-2222-4333-8444-555555555555", reference: "vault://project/secret/1", name: "TEST_TOKEN",
    purpose: "provider", provider: "vault", project_id: P, environment_id: null, version: 1, state: "active",
    created_at: "2026-12-07T00:00:00Z", rotated_at: null, revoked_at: null, last_accessed_at: null,
  };
  const stored: typeof created[] = [];
  const posted = await api(page, {
    ...base(),
    "GET v1/secrets/provider": { provider: "vault", production_grade: true, configured: true },
    [`GET ${v1}/secrets`]: () => ({ body: { items: stored } }),
    [`GET ${v1}/delivery/environments`]: fx("delivery_environments"),
    [`POST ${v1}/secrets`]: (body: unknown) => {
      const result = { ...created, name: (body as { name: string }).name };
      stored.push(result);
      return { body: result };
    },
  });
  await page.goto(`/projects/${P}/secrets`);
  await expect(page.getByRole("heading", { name: "Project secrets" })).toBeVisible();
  await expect(page.getByText("A production grade provider is configured.")).toBeVisible();
  await capture(page, "project-secrets");
  await page.getByLabel("Secret name").fill("test_token");
  await page.getByLabel("Secret value").fill(secretValue);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Store secret" }).click();
  await expect(page.getByText("Server confirmed the change")).toBeVisible();
  await expect(page.getByText("TEST_TOKEN").first()).toBeVisible();
  await expect(page.getByText(secretValue)).toHaveCount(0);
  expect(posted.find((item) => item.path.endsWith("/secrets"))?.body).toMatchObject({ name: "TEST_TOKEN", value: secretValue });
});

test("Quality report and Recovery proposal review", async ({ page }) => {
  const q = fx("quality_run");
  const rc = fx("recovery_case_awaiting");
  const proposal = fx("recovery_proposal");
  await api(page, {
    ...base(),
    [`GET ${v1}/quality/runs/${q.id}`]: q,
    [`GET ${v1}/quality/runs/${q.id}/gate`]: fx("quality_gate"),
    [`GET ${v1}/quality/runs/${q.id}/checks`]: fx("quality_checks"),
    [`GET ${v1}/quality/runs/${q.id}/plan`]: fx("quality_plan"),
    [`GET ${v1}/recovery/cases/${rc.id}`]: rc,
    [`GET ${v1}/recovery/cases/${rc.id}/proposals/${rc.current_proposal_id}`]: proposal,
    [`GET ${v1}/recovery/cases/${rc.id}/events`]: fx("recovery_events"),
  });
  await page.goto(`/projects/${P}/quality/${q.id}`);
  await expect(page.getByText("Current decision")).toBeVisible();
  await expect(page.getByRole("link", { name: "Markdown report" })).toHaveAttribute("href", new RegExp(`/quality/runs/${q.id}/report\\?format=markdown`));
  await page.goto(`/projects/${P}/recovery/${rc.id}`);
  await expect(page.getByText("A repair proposal is waiting for your decision")).toBeVisible();
  await page.getByRole("tab", { name: "Proposal" }).click();
  await expect(page.getByText("Exact changes")).toBeVisible();
  await expect(page.getByText("recomputed and valid")).toBeVisible();
  await capture(page, "recovery-proposal");
});

test("Delivery case review, deployment capabilities and honest provider status", async ({ page }) => {
  const dc = fx("delivery_case_awaiting");
  await api(page, {
    ...base(),
    [`GET ${v1}/delivery/cases/${dc.id}`]: dc,
    [`GET ${v1}/delivery/cases/${dc.id}/changeset`]: fx("delivery_changeset_awaiting"),
    [`GET ${v1}/delivery/cases/${dc.id}/events`]: fx("delivery_case_events"),
    [`GET ${v1}/delivery/cases/${dc.id}/report`]: fx("delivery_report"),
    [`GET ${v1}/delivery/capabilities`]: fx("delivery_capabilities"),
    [`GET ${v1}/delivery/environments`]: fx("delivery_environments"),
    [`GET ${v1}/delivery/targets`]: fx("delivery_targets"),
  });
  await page.goto(`/projects/${P}/delivery/${dc.id}`);
  await expect(page.getByText("The change set is waiting for an owner/admin decision")).toBeVisible();
  await capture(page, "delivery-review");
  await page.getByRole("button", { name: "Review and approve" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Approve change set" })).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await page.goto(`/projects/${P}/deployments`);
  await expect(page.getByText("No live deployment provider is integrated")).toBeVisible();
  await expect(page.getByText(/not real deployments and never reach a real environment/)).toBeVisible();
  await expect(page.getByText("fake · not live").first()).toBeVisible();
});

test("keyboard: skip link and focusable navigation", async ({ page, isMobile }) => {
  test.skip(isMobile, "keyboard navigation is a desktop check");
  await api(page, base());
  await page.goto("/overview");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main")).toBeVisible();
});


test("understanding follows scoped pathways and learning resumes without automatic inference", async ({page}) => {
  const view=fx("understanding"), version=view.version_id;
  const posted=await api(page,base());
  await page.goto(`/projects/${P}/understand?version=${version}`);
  await expect(page.getByRole("heading",{name:"What this project does",exact:true})).toBeVisible();
  await expect(page.getByRole("region",{name:"Source excerpt",exact:true})).toContainText("README.md");
  await expect(page.getByText(/The scene is a bounded excerpt/)).toBeVisible();
  await page.getByLabel("Explanation depth",{exact:true}).selectOption("developer");
  await expect(page.getByRole("heading",{name:"Follow the implementation",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Features & pathways",exact:true}).click();
  const feature=view.topics.find((topic:{category:string})=>topic.category==="feature");
  await expect(page.getByRole("heading",{name:feature.title,exact:true})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Explanatory pathway",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Next step",exact:true}).click();
  const step=feature.steps[1];
  await expect(page.getByRole("region",{name:"Selected explanation step",exact:true})).toContainText(step.explanation);
  const proof=step.evidence.find((ref:{symbol_id:string})=>ref.symbol_id===step.entity_id);
  await expect(page.getByRole("region",{name:"Source excerpt",exact:true})).toContainText(proof.path);
  await page.goto(`/projects/${P}/learn?version=${version}`);
  await page.getByRole("button",{name:"Project story",exact:true}).click();
  await page.getByRole("button",{name:"Check your understanding",exact:true}).click();
  const practice=page.getByRole("region",{name:"Optional comprehension check",exact:true});
  await practice.getByRole("button",{name:"README.md",exact:true}).click();
  await expect(practice.getByText(/Correct source location/)).toBeVisible();
  await page.getByRole("button",{name:"Mark reviewed",exact:true}).click();
  await page.reload();
  await expect(page.getByRole("button",{name:"Mark unread",exact:true})).toBeVisible();
  expect(posted.some(call=>call.path.includes("/explanations"))).toBe(false);
  await expectAccessible(page);
});

test("understanding rejects an unavailable explicit source without substituting another version",async({page})=>{
  const posted=await api(page,base());
  await page.goto(`/projects/${P}/understand?version=ffffffff-ffff-4fff-8fff-ffffffffffff`);
  await expect(page.getByRole("alert").filter({hasText:"another version has not been substituted"})).toBeVisible();
  await expect(page.getByTestId("observatory-canvas")).toHaveCount(0);
  expect(posted.some(call=>call.path.includes("/explanations"))).toBe(false);
  await expectAccessible(page);
});


test("Code Explorer never substitutes an unavailable explicit analysis",async({page})=>{
  const posted=await api(page,base());
  const reads:string[]=[];
  page.on('request',r=>{if(new URL(r.url()).pathname.endsWith('/code/source'))reads.push(r.url());});
  await page.goto(`/projects/${P}/code?analysis=00000000-0000-4000-8000-000000000000&file=README.md`);
  await expect(page.getByRole('heading',{name:'This source analysis is unavailable',exact:true})).toBeVisible();
  await expect(page.locator('.cm-editor')).toHaveCount(0);
  expect(reads).toEqual([]);
  expect(posted.filter(r=>r.path.endsWith('/explanations'))).toEqual([]);
});

test("Code Explorer focus preserves immutable source and does not trigger inference",async({page})=>{
  const posted=await api(page,base()),a=fx('repo_analyses').items[0];
  await page.goto(`/projects/${P}/code?${new URLSearchParams({analysis:a.id,version:a.snapshot_id,file:'README.md'})}`);
  await expect(page.getByLabel('Source of README.md')).toContainText('Isolated source-view contract fixture');
  await page.getByRole('button',{name:'Focus reading',exact:true}).click();
  await expect(page.getByRole('button',{name:'Focus reading',exact:true})).toHaveAttribute('aria-pressed','true');
  await expect(page.getByRole('tree',{name:'Repository file tree'})).toHaveCount(0);
  await expect(page.getByRole('complementary',{name:'Contextual source intelligence'})).toHaveCount(0);
  await expect(page.locator('.cm-editor')).toHaveCount(1);
  const url=new URL(page.url());
  expect(url.searchParams.get('analysis')).toBe(a.id);
  expect(url.searchParams.get('version')).toBe(a.snapshot_id);
  expect(posted.filter(r=>r.path.endsWith('/explanations'))).toEqual([]);
  await expectAccessible(page);
});

test("a project opens at its purpose before following a feature into architecture", async ({ page }) => {
  const view = fx("understanding");
  const feature = view.topics.find((topic: {category:string}) => topic.category === "feature");
  await api(page, {
    ...base(), ...understandingRoutes(),
    [`GET ${v1}/repository/snapshots/${view.version_id}/context`]: { ...fx("understanding_context"), project_id:P },
    [`POST platform/projects/${P}/visit`]: { recorded:true },
  });
  await page.goto(`/projects/${P}/guide?version=${view.version_id}&analysis=${view.analysis_id}`);
  await expect(page.getByRole("heading", { name:"Purpose", exact:true })).toBeVisible();
  await page.getByRole("button", { name:feature.title, exact:true }).click();
  await expect(page.locator("#topic-detail")).toBeFocused();
  await page.getByRole("button", { name:"Explore connections →" }).click();
  await expect(page.getByRole("heading", { name:"Explore connections" })).toBeVisible();
  await expect(page.getByLabel("Find a file or symbol")).toBeVisible();
  await expect(page.getByRole("heading", {name:"Choose a connection"})).toBeVisible();
  await page.getByRole("button", {name:/implements · index/}).click();
  await expect(page.locator("#edge-detail")).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
