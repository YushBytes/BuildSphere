/**
 * LIVE end-to-end (Phase 11): a real browser, the real production build and a REAL BuildSphere backend. No request is
 * intercepted or mocked. Proves the frontend and backend agree on contracts, identity, tenant isolation and honest
 * provider status, end to end through the server-side proxy.
 */
import { randomUUID } from "node:crypto";

import { type Browser, expect, type Page, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const KEY = process.env.LIVE_API_KEY ?? "";
const run = randomUUID().slice(0, 8);

async function onboard(page: Page, who: string) {
  await page.goto("/onboarding");
  await page.getByLabel(/^Name/).fill(`${who} ${run}`);
  await page.getByLabel(/^Email/).fill(`${who.toLowerCase()}-${run}@example.com`);
  await page.getByRole("button", { name: "Create and continue" }).click();
  await expect(page).not.toHaveURL(/onboarding/);
}

async function workspaceAndProject(page: Page, who: string): Promise<{ id: string; name: string }> {
  await page.goto("/settings");
  await page.getByLabel(/Create (a|another) workspace/).fill(`${who} Workspace ${run}`);
  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page.getByText(`${who} Workspace ${run}`, { exact: true }).filter({ visible: true }).first()).toBeVisible();
  const name = `${who} Project ${run}`;
  await page.goto("/projects/new");
  await page.getByLabel(/^Name/).fill(name);
  await page.getByLabel("Description").fill("Live end-to-end project");
  await page.getByRole("button", { name: "Create project" }).click();
  await page.waitForURL(/\/projects\/[0-9a-f-]{36}/);
  const id = /\/projects\/([0-9a-f-]{36})/.exec(page.url())?.[1] ?? "";
  expect(id).not.toBe("");
  return { id, name };
}

async function fresh(browser: Browser): Promise<Page> {
  return (await browser.newContext()).newPage();
}

test("an owner confirms an archived project's erasure and can read the durable fence receipt", async ({ browser }, info) => {
  const page = await fresh(browser);
  await onboard(page, "PrivacyOwner");
  const project = await workspaceAndProject(page, "PrivacyOwner");
  await page.goto("/settings");
  await expect(page.getByLabel("Effective delivery policy", { exact: true })).toBeVisible();
  const desktop = page.viewportSize();
  for (const width of [820, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  if (desktop) await page.setViewportSize(desktop);
  const archived = await page.request.post(`/api/bs/platform/projects/${project.id}/archive`);
  expect(archived.ok()).toBeTruthy();
  await page.goto("/settings");
  const privacy = page.getByRole("region", { name: "Project privacy" });
  await privacy.getByLabel("Archived project", { exact: true }).selectOption(project.id);
  const confirm = privacy.getByRole("button", { name: "Confirm permanent erasure", exact: true });
  await expect(confirm).toBeDisabled();
  await privacy.getByLabel("Type the exact project ID").fill(project.id);
  await privacy.getByRole("checkbox", { name: /audit records and authorized backups/ }).check();
  await expect(confirm).toBeEnabled();
  await privacy.screenshot({ path: info.outputPath("privacy-confirmation.png") });
  await confirm.click();
  await expect(privacy.getByText("Access fenced. Awaiting private maintenance")).toBeVisible();
  await page.reload();
  await expect(privacy.getByText("Access fenced. Awaiting private maintenance")).toBeVisible();
  expect((await page.request.get(`/api/bs/platform/projects/${project.id}`)).status()).toBe(409);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  const axe = await new AxeBuilder({ page }).include('[aria-labelledby="privacy-title"]').analyze();
  expect(axe.violations).toEqual([]);
  await privacy.screenshot({ path: info.outputPath("privacy-mobile-receipt.png") });
});

test("a person onboards, creates a workspace and project, and their idea persists in the real backend", async ({ browser }) => {
  const page = await fresh(browser);
  await onboard(page, "Alice");
  const project = await workspaceAndProject(page, "Alice");
  await page.goto("/operations");
  await page.getByRole("button", { name: "Open page search (Ctrl K)" }).click();
  const search = page.getByRole("dialog", { name: "Search BuildSphere pages" });
  await search.getByRole("textbox", { name: "Search pages" }).fill(project.name);
  await search.getByRole("button", { name: new RegExp(`${project.name}.*Open project`) }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${project.id}$`));
  await page.goto(`/projects/${project.id}/intelligence`);
  await page.getByLabel(/^Title/).fill("Class booking");
  await page.getByLabel(/^Description/).first().fill("Members book gym classes and pay online.");
  await page.getByRole("button", { name: "Submit idea" }).click();
  await expect(page.getByRole("button", { name: "Save idea" })).toBeVisible();
  await page.reload();  // persisted server-side, not just in the page
  await expect(page.getByLabel(/^Title/)).toHaveValue("Class booking");
  // Honest provider status from the real capability endpoint: fake providers are labelled, never shown as live.
  await page.goto(`/projects/${project.id}/deployments`);
  await expect(page.getByText("No live deployment provider is integrated")).toBeVisible();
  await expect(page.getByText(/deterministic FAKE provider .* not real deployments/)).toBeVisible();
  await page.goto("/approvals");
  await expect(page.getByText("Nothing is waiting for a decision")).toBeVisible();
});

test("another organization's project is not visible, in the UI or through the proxy", async ({ browser }) => {
  const alice = await fresh(browser);
  await onboard(alice, "Owner");
  const project = await workspaceAndProject(alice, "Owner");
  const mallory = await fresh(browser);
  await onboard(mallory, "Mallory");
  await mallory.goto(`/projects/${project.id}`);
  await expect(mallory.getByText(project.name)).toHaveCount(0);
  for (const path of ["runs", "intelligence/overview", "delivery/cases", "quality/runs", "agent-approvals"]) {
    const r = await mallory.request.get(`/api/bs/v1/projects/${project.id}/${path}`);
    expect([403, 404], path).toContain(r.status());
  }
  expect([403, 404]).toContain((await mallory.request.get(`/api/bs/platform/projects/${project.id}/audit-logs`)).status());
});

test("an identity the API does not accept is sent back to onboarding", async ({ browser, baseURL }) => {
  const context = await browser.newContext();
  await context.addCookies([{ name: "bs_dev_user", value: randomUUID(), url: baseURL ?? "http://127.0.0.1:3200", httpOnly: true }]);
  const page = await context.newPage();
  await page.goto("/");
  await page.waitForURL(/\/onboarding\?reason=identity/);
  await expect(page.getByText("Your identity was not accepted")).toBeVisible();
});

test("the proxy is not open, marks content inert, and the server key never reaches the browser", async ({ browser }) => {
  const page = await fresh(browser);
  const health = await page.request.get("/api/bs/health");
  expect(health.status()).toBe(200);
  expect(health.headers()["content-security-policy"]).toContain("default-src 'none'");
  expect((await page.request.get("/api/bs/docs")).status()).toBe(404);
  expect((await page.request.get("/api/bs/openapi.json")).status()).toBe(404);
  expect((await page.request.get("/api/bs/v1/projects/x/runs")).status()).toBe(401); // no identity
  await onboard(page, "Bob");
  const urls = new Set<string>();
  page.on("response", (r) => {
    if (r.url().includes("/_next/static/") && r.url().endsWith(".js")) urls.add(r.url());
  });
  await page.goto("/");
  await page.goto("/settings");
  await expect(page.getByText("Account and identity")).toBeVisible();
  const texts = [await page.content()];
  for (const url of urls) texts.push(await (await page.request.get(url)).text());
  expect(KEY.length).toBeGreaterThan(0);
  expect(urls.size).toBeGreaterThan(0);
  for (const text of texts) expect(text.includes(KEY)).toBe(false);
});

test("an owner runs BuildSphere Bench end to end and sees honest readiness", async ({ browser }) => {
  const page = await fresh(browser);
  await onboard(page, "Carol");
  const project = await workspaceAndProject(page, "Carol");
  await page.goto(`/projects/${project.id}/bench`);
  await expect(page.getByRole("heading", { name: "BuildSphere Bench" })).toBeVisible();
  await page.getByLabel(/^Label/).fill("live-e2e");
  await page.getByRole("button", { name: "Start run" }).click();
  await page.waitForURL(new RegExp(`/projects/${project.id}/bench/[0-9a-f-]{36}`));
  // The run executes on the compose stack's real Boom worker; nothing is mocked.
  await expect(page.getByText("Scripted mode", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Scores appear when the run completes.")).toBeHidden({ timeout: 60_000 });
  await expect(page.getByText("sandbox-policy")).toBeVisible();
  await expect(page.getByRole("link", { name: "JSON report" })).toBeVisible();
  const report = await page.request.get((await page.getByRole("link", { name: "JSON report" }).getAttribute("href")) ?? "");
  expect(report.status()).toBe(200);
  const doc = await report.json();
  expect(doc.provenance.provider.mode).toBe("scripted");
  expect(doc.summary.tasks_selected).toBe(31);
  await page.goto("/readiness");
  await expect(page.getByText(/Not production ready|No critical blockers/)).toBeVisible();
  const authGate = page.getByRole("link", { name: "Production authentication (OIDC)", exact: true });
  await authGate.click();
  await expect(page).toHaveURL(/#release-check-auth\.production$/);
  const authEvidence = page.locator('[id="release-check-auth.production"]');
  await expect(authEvidence.getByText("Production authentication (OIDC)", { exact: true })).toBeVisible();
  await expect(authEvidence.getByText(/^Evidence:/)).toBeVisible();
});
