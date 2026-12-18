import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("renders a real private gVisor application and removes it on stop", async ({page, request}) => {
  const fixture = JSON.parse(await readFile("test-results-preview/fixture.json", "utf8"));
  const path = `/projects/${fixture.project}/preview`;
  const api = `/api/bs/v1/projects/${fixture.project}/preview`;
  const login = await page.request.post("/api/session", {data: {userId: fixture.user}});
  expect(login.ok()).toBe(true);
  expect((await request.get(`${api}/versions/${fixture.version}`)).ok()).toBe(false);
  await page.setViewportSize({width: 1440, height: 1000});
  await page.goto(path);
  await expect(page.getByRole("heading", {name: "Deployment Preview"})).toBeVisible();
  const start = page.getByRole("button", {name: "Start", exact: true});
  const stop = page.getByRole("button", {name: "Stop", exact: true});
  const frame = page.locator("iframe");
  try {
    const started = performance.now();
    await start.click();
    await expect(page.frameLocator("iframe").getByRole("heading", {name: "Garden catalog"})).toBeVisible({timeout: 50_000});
    console.log(`Actual Start-to-render latency: ${Math.round(performance.now() - started)} ms`);
    await expect(frame).toHaveAttribute("sandbox", "");
    await frame.scrollIntoViewIfNeeded();
    await page.frameLocator("iframe").getByText("Inventory", {exact: true}).click({timeout: 8_000});
    await expect(page.frameLocator("iframe").getByText("Seasonal plants", {exact: true})).toBeVisible();
    await page.screenshot({path: "test-results-preview/running-desktop.png"});
    await page.getByRole("button", {name: "Tablet", exact: true}).click();
    await expect(frame).toHaveAttribute("width", "768");
    await page.getByRole("button", {name: "Mobile", exact: true}).click();
    await expect(frame).toHaveAttribute("title", "Mobile private application preview");
    await expect(frame).toHaveAttribute("width", "390");
    await page.setViewportSize({width: 390, height: 844});
    await page.screenshot({path: "test-results-preview/running-mobile.png", fullPage: true});
    await page.getByRole("button", {name: "Logs", exact: true}).click();
    await expect(page.getByText("Serving verified static files", {exact: false})).toBeVisible();
  } catch (error) {
    if (!page.isClosed()) await stop.click({timeout: 3_000}).catch(() => {});
    throw error;
  }
  await stop.click();
  await expect(frame).toHaveCount(0);
  await expect(start).toBeEnabled({timeout: 15_000});
});
