import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("operates an isolated application browser through the real workspace", async ({page}) => {
  const fixture = JSON.parse(await readFile("test-results-preview/modern-fixture.json", "utf8"));
  await page.request.post("/api/session", {data:{userId:fixture.user}});
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(`/projects/${fixture.project}/preview`);
  await page.getByRole("button",{name:"Start",exact:true}).click();
  const screen = page.getByRole("img",{name:"Interactive application in the isolated browser"});
  const base = `/api/bs/v1/projects/${fixture.project}/preview`;
  try {
    await expect(screen).toBeVisible({timeout:60000});
    await expect(page.locator("iframe")).toHaveCount(0);
    await page.screenshot({path:"test-results-preview/running-interactive-desktop.png",fullPage:true});
    const initial = await screen.getAttribute("src");
    await page.getByRole("button",{name:"Tab",exact:true}).click();
    await page.getByRole("button",{name:"Enter",exact:true}).click();
    await expect(screen).not.toHaveAttribute("src",initial!);
    await page.getByRole("button",{name:"Tab",exact:true}).click();
    await page.getByLabel("Type into focused application field").fill("orchid");
    await page.getByRole("button",{name:"Send text",exact:true}).click();
    await page.getByRole("button",{name:"Enter",exact:true}).click();
    await expect(page.getByRole("button",{name:"Refresh view",exact:true})).toBeEnabled();
    const current = await (await page.request.get(`${base}/runs/current`)).json();
    const saved = await page.request.post(`${base}/runs/${current.id}/observe`, {data:{version_id:fixture.version,path:"/state"}});
    expect(saved.ok()).toBe(true);
    expect((await saved.json()).document).toContain("orchid");
    await page.getByRole("button",{name:"Tablet",exact:true}).click();
    await page.setViewportSize({width:820,height:1050});
    await expect(page.getByRole("button",{name:"Refresh view",exact:true})).toBeEnabled();
    await page.screenshot({path:"test-results-preview/running-interactive-tablet.png",fullPage:true});
    await page.getByRole("button",{name:"Mobile",exact:true}).click();
    await page.setViewportSize({width:390,height:844});
    await expect(screen).toBeVisible();
    await expect(page.getByRole("button",{name:"Refresh view",exact:true})).toBeEnabled();
    await page.screenshot({path:"test-results-preview/running-interactive-mobile.png",fullPage:true});
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
    const accessibility = await new AxeBuilder({page}).include('section[aria-labelledby="deployment-preview-heading"]').analyze();
    expect(accessibility.violations).toEqual([]);
    await page.getByRole("button",{name:"Diagnose",exact:true}).click();
    await page.getByRole("button",{name:"Diagnose this run",exact:true}).click();
    await expect(page.getByRole("heading",{name:"AI hypothesis",exact:true})).toBeVisible({timeout:90_000});
    await expect(page.getByRole("heading",{name:"Next check",exact:true})).toBeVisible();
    await page.getByText("Runtime observation",{exact:true}).click();
    await expect(page.getByText('"stage": "running"',{exact:false})).toBeVisible();
    await page.getByRole("button",{name:"Passive fallback",exact:true}).click();
    await expect(page.locator("iframe")).toBeVisible();
    await page.getByRole("button",{name:"Desktop",exact:true}).click();
    await expect.poll(() => page.locator("iframe").evaluate(frame => {
      const canvas = frame.parentElement?.parentElement;
      return Boolean(canvas && canvas.scrollWidth <= canvas.clientWidth + 1);
    })).toBe(true);
    for (const [link, heading] of [
      ["Browser journeys", "AI User Testing Lab"],
      ["API workflows", "Backend Testing Lab"],
    ]) {
      await page.getByRole("navigation", { name: "Test this private preview" }).getByRole("link", { name: link }).click();
      await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
      await expect(page.getByText(`Running version ${fixture.version.slice(0, 8)}`, { exact: true })).toBeVisible();
      await page.goBack();
      await expect(page.getByRole("navigation", { name: "Test this private preview" })).toBeVisible();
    }
  } finally {
    const stopping = page.waitForResponse(response =>
      new URL(response.url()).pathname.startsWith(`${base}/runs/`) &&
      response.url().endsWith("/stop") && response.request().method() === "POST",
    );
    await page.getByRole("button",{name:"Stop",exact:true}).click();
    const stopped = await stopping;
    expect(stopped.status(), "The browser must keep its session open through the stop response").toBe(200);
    await expect.poll(async () => {
      const current = await page.request.get(`${base}/runs/current`);
      expect(current.status()).toBe(200);
      return (await current.json()).stage;
    }, {timeout:30_000}).toBe("stopped");
  }
  await expect(screen).toHaveCount(0);
});
