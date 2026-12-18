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
    const details = frame.contentFrame().locator("details");
    const inventory = details.getByText("Inventory", {exact: true});
    const bounds = await frame.boundingBox();
    if (!bounds) throw new Error("The running application viewport is not visible");
    // Convert the iframe's logical coordinates to the displayed canvas scale.
    const point = await inventory.evaluate(element => {
      const rect = element.getBoundingClientRect();
      return { x: rect.left + 20, y: rect.top + rect.height / 2, viewportWidth: window.innerWidth };
    });
    const scale = bounds.width / point.viewportWidth;
    await page.mouse.click(bounds.x + point.x * scale, bounds.y + point.y * scale);
    await expect(details).toHaveAttribute("open", "");
    await expect(details).toContainText("Seasonal plants");
    await page.screenshot({path: "test-results-preview/running-desktop.png"});
    await inventory.press("Enter");
    await expect(details).not.toHaveAttribute("open");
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
