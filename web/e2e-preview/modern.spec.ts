import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("operates an isolated application browser through the real workspace", async ({page}) => {
  const fixture = JSON.parse(await readFile("test-results-preview/modern-fixture.json", "utf8"));
  await page.request.post("/api/session", {data:{userId:fixture.user}});
  await page.setViewportSize({width:1440,height:1000});
  await page.goto(`/projects/${fixture.project}/preview`);
  await page.getByRole("button",{name:"Start",exact:true}).click();
  const screen = page.getByRole("img",{name:"Interactive application in the isolated browser"});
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
    await page.getByRole("button",{name:"Mobile",exact:true}).click();
    await page.setViewportSize({width:390,height:844});
    await expect(screen).toBeVisible();
    await page.screenshot({path:"test-results-preview/running-interactive-mobile.png",fullPage:true});
    await page.getByRole("button",{name:"Passive fallback",exact:true}).click();
    await expect(page.locator("iframe")).toBeVisible();
  } finally {
    await page.getByRole("button",{name:"Stop",exact:true}).click();
  }
  await expect(screen).toHaveCount(0);
});
