import { readFile, writeFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("compares real immutable versions and detects a reintroduced health failure", async ({
  page,
}) => {
  test.setTimeout(420_000);
  page.setDefaultTimeout(15_000);
  const fixture = JSON.parse(
    await readFile("test-results-preview/evolution-fixture.json", "utf8"),
  );
  await page.request.post("/api/session", { data: { userId: fixture.user } });
  const project = `/projects/${fixture.project}`;
  const base = `/api/bs/v1${project}`;
  const api = async (method: "get" | "post", path: string, data?: unknown) => {
    const response = await page.request[method](base + path, {
      data,
      timeout: 60_000,
    });
    expect(response.ok(), `${path}: ${await response.text()}`).toBeTruthy();
    return response.json();
  };
  const plan = {
    title: "Approved orchard health contract",
    steps: [
      {
        title: "Read status",
        method: "GET",
        path: "/health",
        identity: "none",
        body: null,
        expected_status: 200,
        category: "contract",
        assertions: [
          {
            kind: "json_equals",
            pointer: "/status",
            expected: "ok",
            schema_value: {},
          },
        ],
      },
    ],
  };
  const reviews = [];
  for (const [index, version] of fixture.versions.entries()) {
    const runtime = await api("post", "/preview/runs", { version_id: version });
    try {
      await expect
        .poll(async () => (await api("get", "/preview/runs/current")).stage, {
          timeout: 60_000,
        })
        .toBe("running");
      async function replay(
        tool: string,
        permission: string,
        button: string,
        route: string,
      ) {
        const finding = reviews[0].findings.find(
          (item: { handoff?: { tool: string } }) => item.handoff?.tool === tool,
        );
        expect(finding).toBeTruthy();
        await page.goto(
          `${project}/${tool}?${new URLSearchParams({ insight: finding.id, review: reviews[0].id, version })}`,
        );
        await page
          .getByRole("button", { name: "Use Insights revalidation context" })
          .click();
        const authorization = page.getByLabel(permission, { exact: true });
        await expect(authorization).not.toBeChecked();
        await expect(
          page.getByRole("button", { name: button, exact: true }),
        ).toBeDisabled();
        await authorization.check();
        const saved = page.waitForResponse(
          (response) =>
            response.url().endsWith(route) &&
            response.request().method() === "POST",
        );
        await page.getByRole("button", { name: button, exact: true }).click();
        const response = await saved;
        expect(response.ok(), await response.text()).toBeTruthy();
        const draft = await response.json();
        expect(draft.status).toBe("review");
        expect(draft.evidence).toEqual([]);
        return draft;
      }
      const draft =
        index === 1
          ? await replay(
              "backend-testing",
              "I authorize these target paths, methods and selected credentials.",
              "Review original read-only scenario",
              "/backend-testing/runs",
            )
          : await api("post", "/backend-testing/runs", {
              target: {
                kind: "preview",
                authorized: true,
                version_id: version,
                preview_run_id: runtime.id,
                allowed_paths: ["/health"],
                allowed_methods: ["GET"],
              },
              goal: "Check the approved identical JSON health contract",
              plan,
            });
      await api("post", `/backend-testing/runs/${draft.id}/execute`, {
        approve_plan: true,
        plan_hash: draft.plan_hash,
      });
      await expect
        .poll(
          async () =>
            (await api("get", `/backend-testing/runs/${draft.id}`)).status,
          { timeout: 60_000 },
        )
        .toBe(index === 1 ? "passed" : "failed");
      const browser =
        index === 1
          ? await replay(
              "user-testing",
              "I own this target or have permission to test the approved scope.",
              "Review original browser assertions",
              "/user-testing/plans",
            )
          : await api("post", "/user-testing/plans", {
              target: {
                kind: "preview",
                authorized: true,
                version_id: version,
                preview_run_id: runtime.id,
                viewport: "mobile",
              },
              goal: "Verify the reviewed service readiness heading",
              plan: {
                persona: "Simulated service visitor",
                task: "Read the service readiness heading",
                steps: [
                  {
                    title: "Confirm service readiness",
                    action: "assert",
                    role: "heading",
                    name: "Service healthy",
                    value: "",
                    assertion: "text_visible",
                    expected: "Service healthy",
                  },
                ],
              },
            });
      expect(browser.status).toBe("review");
      await api("post", `/user-testing/sessions/${browser.id}/execute`, {
        approve_plan: true,
        plan_hash: browser.plan_hash,
      });
      await expect
        .poll(
          async () =>
            (await api("get", `/user-testing/sessions/${browser.id}`)).status,
          { timeout: 60_000 },
        )
        .toBe(index === 1 ? "passed" : "failed");
      reviews.push(
        await api("post", "/insights/reviews", {
          version_id: version,
          objective: "reliability",
          required: ["source", "api", "browser"],
        }),
      );
    } finally {
      await api("post", `/preview/runs/${runtime.id}/stop`, {
        version_id: version,
      });
      await expect
        .poll(async () => (await api("get", "/preview/runs/current")).stage)
        .toBe("stopped");
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${project}/evolution`);
  await expect(
    page
      .getByRole("navigation", { name: "Version timeline" })
      .getByRole("button"),
  ).toHaveCount(3);
  await expect(
    page.getByRole("heading", { name: "Changed files" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results-preview/running-evolution-source.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Architecture", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Extracted functionality" }),
  ).toBeVisible();
  await expect(
    page.getByText("removed endpoint", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results-preview/running-evolution-architecture.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Validation", exact: true }).click();
  await expect(page.getByText(/reintroduced/)).toHaveCount(2);
  await page
    .getByLabel("Baseline", { exact: true })
    .selectOption(fixture.versions[0]);
  await page
    .getByLabel("Candidate", { exact: true })
    .selectOption(fixture.versions[1]);
  await expect(page.getByText(/verified resolved/)).toHaveCount(2);
  const receiptPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export validation summary" }).click();
  const receipt = await receiptPromise;
  await receipt.saveAs("test-results-preview/evolution-validation.json");
  const exported = JSON.parse(
    await readFile("test-results-preview/evolution-validation.json", "utf8"),
  );
  expect(exported.certification).toBe(false);
  expect(JSON.stringify(exported)).not.toContain("comparison_environment");
  await page.setViewportSize({ width: 820, height: 1050 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(820);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  const axe = await new AxeBuilder({ page }).include("main").analyze();
  expect(axe.violations).toEqual([]);
  const frames = await page.evaluate(
    () =>
      new Promise<number[]>((resolve) => {
        const intervals: number[] = [];
        let last = 0;
        function sample(now: number) {
          if (last) intervals.push(now - last);
          last = now;
          if (intervals.length === 60) resolve(intervals);
          else requestAnimationFrame(sample);
        }
        requestAnimationFrame(sample);
      }),
  );
  await page.screenshot({
    path: "test-results-preview/running-evolution-mobile.png",
    fullPage: true,
  });
  await writeFile(
    "test-results-preview/evolution-evidence.json",
    JSON.stringify(
      {
        versions: fixture.versions,
        review_ids: reviews.map((row) => row.id),
        axe: axe.violations,
        idle_frame_intervals_ms: frames,
        exported,
      },
      null,
      2,
    ),
  );
});
