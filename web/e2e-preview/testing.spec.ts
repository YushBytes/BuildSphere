import { readFile, writeFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("reviews an actual AI plan and measures private application journeys", async ({page}) => {
  test.setTimeout(420_000);
  page.setDefaultTimeout(15_000);
  const fixture = JSON.parse(await readFile("test-results-preview/modern-fixture.json", "utf8"));
  await page.request.post("/api/session", {data:{userId:fixture.user}});
  const preview = `/api/bs/v1/projects/${fixture.project}/preview`;
  const lab = `/api/bs/v1/projects/${fixture.project}/user-testing`;
  const started = await page.request.post(`${preview}/runs`, {data:{version_id:fixture.version}});
  expect(started.status()).toBe(202);
  const run = await started.json();
  try {
    await expect.poll(async()=> (await (await page.request.get(`${preview}/runs/current`)).json()).stage,
      {timeout:60_000}).toBe("running");
    await page.setViewportSize({width:1440,height:1000});
    await page.goto(`/projects/${fixture.project}/user-testing`);
    await page.getByLabel("What should the simulated user accomplish?").fill("A simulated gardener visits the greenhouse using the Visit greenhouse link.");
    await page.getByLabel("I own this target").check();
    await page.getByLabel("Allow interactions using disposable preview data.").check();
    await page.getByRole("button",{name:"Generate persona and task",exact:true}).click();
    await expect(page.getByRole("button",{name:"Edit plan",exact:true})).toBeVisible({timeout:150_000});
    await page.screenshot({path:"test-results-preview/running-testing-review.png",fullPage:true});
    await page.getByRole("button",{name:"Edit plan",exact:true}).click();
    while(await page.getByRole("button",{name:"Remove step",exact:true}).count()>1)
      await page.getByRole("button",{name:"Remove step",exact:true}).last().click();
    await page.getByLabel("Step title",{exact:true}).fill("Enter a disposable plant");
    await page.getByRole("combobox",{name:"Action",exact:true}).selectOption("fill");
    await page.getByRole("combobox",{name:"Control role",exact:true}).selectOption("textbox");
    await page.getByLabel("Exact accessible name",{exact:true}).fill("Plant name");
    await page.getByLabel("Disposable input",{exact:true}).fill("orchid");
    await page.getByRole("combobox",{name:"Deterministic assertion",exact:true}).selectOption("control_visible");
    await page.getByLabel("Expected result",{exact:true}).fill("Plant name");
    await page.getByRole("button",{name:"Add step",exact:true}).click();
    const second = page.getByRole("group",{name:"Step 2",exact:true});
    await second.getByLabel("Step title",{exact:true}).fill("Save the disposable plant");
    await second.getByRole("combobox",{name:"Action",exact:true}).selectOption("click");
    await second.getByRole("combobox",{name:"Control role",exact:true}).selectOption("button");
    await second.getByLabel("Exact accessible name",{exact:true}).fill("Save plant");
    await second.getByRole("combobox",{name:"Deterministic assertion",exact:true}).selectOption("text_visible");
    await second.getByLabel("Expected result",{exact:true}).fill("Saved orchid");
    await page.getByRole("button",{name:"Save reviewed plan",exact:true}).click();
    await expect(page.getByRole("button",{name:"Approve and run",exact:true})).toBeEnabled();
    await page.getByRole("button",{name:"Approve and run",exact:true}).click();
    await expect(page.getByRole("button",{name:"Generate recommendations",exact:true})).toBeVisible({timeout:60_000});
    const frame = page.getByRole("img",{name:/Actual browser evidence for/});
    const lastFrame = await frame.getAttribute("src");
    await page.getByRole("button",{name:"Replay observed steps",exact:true}).click();
    await expect(frame).not.toHaveAttribute("src",lastFrame!);
    await page.getByRole("button",{name:"Pause replay",exact:true}).click();
    await page.getByRole("button",{name:/Save the disposable plant/}).click();
    await page.screenshot({path:"test-results-preview/running-testing-desktop.png",fullPage:true});
    const recommendationResponse=page.waitForResponse(response=>response.url().endsWith("/interpret")&&response.request().method()==="POST",{timeout:120_000});
    await page.getByRole("button",{name:"Generate recommendations",exact:true}).click();
    const interpreted=await recommendationResponse;
    expect(interpreted.status(),await interpreted.text()).toBe(200);
    const interpretation=(await interpreted.json()).interpretation;
    expect(interpretation.findings.length).toBeGreaterThan(0);
    await expect(page.getByRole("button",{name:"Generate recommendations",exact:true})).toBeEnabled({timeout:120_000});
    await page.getByRole("button",{name:"recommendations",exact:true}).click();
    await expect(page.getByRole("heading",{name:"AI interpretations",exact:true})).toBeVisible();
    await expect(page.getByText(interpretation.findings[0].observation,{exact:true})).toBeVisible();
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:"test-results-preview/running-testing-mobile.png",fullPage:true});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
    const accessibility = await new AxeBuilder({page}).include('section[aria-labelledby="user-testing-title"]').analyze();
    expect(accessibility.violations).toEqual([]);
    const sessions = await (await page.request.get(`${lab}/sessions`)).json();
    const measured = await (await page.request.get(`${lab}/sessions/${sessions.items[0].id}`)).json();
    expect(measured.status).toBe("passed");
    expect(measured.evidence.filter((item:{assertion:boolean})=>item.assertion===true)).toHaveLength(2);
    expect(measured.proposal.provider).toBe("ollama");
    expect(measured.interpretation.findings.length).toBeGreaterThan(0);
    await writeFile("test-results-preview/testing-evidence.json",JSON.stringify(measured,null,2));
    const failure = await page.request.post(`${lab}/plans`,{data:{
      goal:"Check a deliberately missing heading in the nursery.",target:{kind:"preview",authorized:true,
        preview_run_id:run.id,version_id:fixture.version,allow_disposable_mutations:true,viewport:"mobile"},
    }});
    expect(failure.status()).toBe(202);
    const failedId = (await failure.json()).id;
    await expect.poll(async()=> (await (await page.request.get(`${lab}/sessions/${failedId}`)).json()).status,
      {timeout:150_000}).toBe("review");
    const draft = await (await page.request.get(`${lab}/sessions/${failedId}`)).json();
    const edited = await page.request.put(`${lab}/sessions/${failedId}/plan`,{data:{...draft.plan,
      task:"Check a deliberately missing heading",steps:[{title:"Find missing heading",action:"assert",role:"heading",
        name:"Missing nursery heading",value:"",assertion:"text_visible",expected:"Missing nursery heading"}],
    }});
    expect(edited.ok()).toBe(true);
    await page.reload();
    await expect(page.getByRole("button",{name:"Approve and run",exact:true})).toBeVisible();
    await page.getByRole("button",{name:"Approve and run",exact:true}).click();
    await expect(page.getByText("Assertion failed",{exact:false})).toBeVisible({timeout:60_000});
    await page.screenshot({path:"test-results-preview/running-testing-failure.png",fullPage:true});
    expect(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)).toBe(false);
    await page.getByLabel("What should the simulated user accomplish?").fill("Inspect the nursery and cancel this test.");
    await page.getByLabel("I own this target").check();
    const created = page.waitForResponse(response => response.url().endsWith("/user-testing/plans") && response.request().method() === "POST");
    await page.getByRole("button",{name:"Generate persona and task",exact:true}).click();
    const cancellationSession = await (await created).json();
    const cancelled = page.waitForResponse(response => response.url().endsWith(`/sessions/${cancellationSession.id}/cancel`));
    await page.getByRole("button",{name:"Cancel test",exact:true}).click({timeout:20_000});
    expect((await cancelled).ok()).toBeTruthy();
    await expect.poll(async()=>{
      const current = await (await page.request.get(`${lab}/sessions/${cancellationSession.id}`)).json();
      return current.status;
    },{timeout:45_000}).toBe("cancelled");
  } finally {
    await page.request.post(`${preview}/runs/${run.id}/stop`,{data:{version_id:fixture.version}});
  }
});
