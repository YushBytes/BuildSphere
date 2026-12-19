import { readFile, writeFile } from "node:fs/promises";
import { cpus, platform, release, totalmem } from "node:os";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("discovers, reviews and validates actual backend pathways and regressions", async ({
  page,
}) => {
  test.setTimeout(360_000);
  page.setDefaultTimeout(15_000);
  const fixture = JSON.parse(
    await readFile("test-results-preview/backend-fixture.json", "utf8"),
  );
  await page.request.post("/api/session", { data: { userId: fixture.user } });
  const preview = `/api/bs/v1/projects/${fixture.project}/preview`;
  const lab = `/api/bs/v1/projects/${fixture.project}/backend-testing`;
  const started = await page.request.post(`${preview}/runs`, {
    data: { version_id: fixture.version },
  });
  expect(started.status()).toBe(202);
  const sourceRun = await started.json();
  try {
    await expect
      .poll(
        async () =>
          (await (await page.request.get(`${preview}/runs/current`)).json())
            .stage,
        { timeout: 60_000 },
      )
      .toBe("running");
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`/projects/${fixture.project}/backend-testing`);
    await page
      .getByRole("button", { name: "Discover APIs", exact: true })
      .click();
    await expect(
      page.getByRole("navigation", { name: "Discovered APIs" }),
    ).toContainText("/health");
    await page
      .getByText("Authorized OpenAPI specification", { exact: true })
      .click();
    await page
      .getByLabel("OpenAPI JSON or YAML", { exact: true })
      .fill(JSON.stringify(fixture.spec));
    await page
      .getByLabel("I authorize ingestion of this specification.")
      .check();
    await page
      .getByRole("button", { name: "Discover APIs", exact: true })
      .click();
    await expect(
      page.getByRole("navigation", { name: "Discovered APIs" }),
    ).toContainText("Declared contract");
    await page.getByText("Credential profiles", { exact: true }).click();
    await page
      .getByRole("combobox", { name: "Primary credential", exact: true })
      .selectOption(fixture.profiles.primary);
    await page
      .getByRole("combobox", { name: "Other-owner credential", exact: true })
      .selectOption(fixture.profiles.other);
    await page
      .getByLabel("Testing goal", { exact: true })
      .fill(
        "Read GET /health and assert that JSON /status equals ok with HTTP status 200.",
      );
    await page
      .getByLabel(
        "I authorize these target paths, methods and selected credentials.",
      )
      .check();
    await page.getByLabel("Allow disposable preview mutations.").check();
    await page
      .getByLabel("Approved paths", { exact: true })
      .fill("/health\n/items\n/items/{id}\n/slow");
    await page
      .getByLabel("Authorize bounded GET/HEAD load tests", { exact: false })
      .check();
    await page
      .getByRole("button", { name: "Generate AI scenario", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Edit scenario", exact: true }),
    ).toBeVisible({ timeout: 150_000 });
    await page.screenshot({
      path: "test-results-preview/running-backend-review.png",
      fullPage: true,
    });
    await page
      .getByRole("button", { name: "Edit scenario", exact: true })
      .click();
    while (
      (await page
        .getByRole("button", { name: "Remove request", exact: true })
        .count()) > 1
    )
      await page
        .getByRole("button", { name: "Remove request", exact: true })
        .last()
        .click();
    while (
      (await page
        .getByRole("button", { name: "Remove assertion", exact: true })
        .count()) > 1
    )
      await page
        .getByRole("button", { name: "Remove assertion", exact: true })
        .last()
        .click();
    await page
      .getByLabel("Scenario title", { exact: true })
      .fill("Verify health response contract");
    await page
      .getByLabel("Request title", { exact: true })
      .fill("Validate health response");
    await page
      .getByRole("combobox", { name: "Method", exact: true })
      .selectOption("GET");
    await page.getByLabel("Path", { exact: true }).fill("/health");
    await page
      .getByRole("combobox", { name: "Identity", exact: true })
      .selectOption("none");
    await page.getByLabel("Expected HTTP status", { exact: true }).fill("200");
    await page
      .getByRole("combobox", { name: "Assertion type", exact: true })
      .selectOption("json_equals");
    await page
      .getByLabel("JSON pointer or header", { exact: true })
      .fill("/status");
    await page.getByLabel("Expected JSON value", { exact: true }).fill('"ok"');
    await page
      .getByRole("button", { name: "Save reviewed scenario", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Approve and execute", exact: true })
      .click();
    await expect(
      page.getByRole("button", {
        name: "Diagnose measured results",
        exact: true,
      }),
    ).toBeVisible({ timeout: 45_000 });
    const rows = await (await page.request.get(`${lab}/runs`)).json();
    const baseline = await (
      await page.request.get(`${lab}/runs/${rows.items[0].id}`)
    ).json();
    expect(baseline.status).toBe("passed");
    expect(baseline.proposal.provider).toBe("ollama");
    await page.getByRole("button", { name: "assertions", exact: true }).click();
    await page.screenshot({
      path: "test-results-preview/running-backend-desktop.png",
      fullPage: true,
    });
    const mutation = await page.request.post(`${lab}/runs`, {
      data: {
        goal: "Change disposable health state for regression verification",
        target: {
          kind: "preview",
          authorized: true,
          version_id: fixture.version,
          preview_run_id: sourceRun.id,
          allowed_paths: ["/control"],
          allowed_methods: ["POST"],
          disposable_mutations: true,
          credentials: { primary: fixture.profiles.primary },
        },
        plan: {
          title: "Change disposable fixture health state",
          steps: [
            {
              title: "Set health failure",
              method: "POST",
              path: "/control",
              identity: "primary",
              body: { broken: true },
              expected_status: 200,
              category: "workflow",
              assertions: [
                {
                  kind: "json_equals",
                  pointer: "/changed",
                  expected: true,
                  schema_value: {},
                },
              ],
            },
          ],
        },
      },
    });
    expect(mutation.status()).toBe(202);
    const control = await mutation.json();
    expect(
      (
        await page.request.post(`${lab}/runs/${control.id}/execute`, {
          data: { approve_plan: true, plan_hash: control.plan_hash },
        })
      ).status(),
    ).toBe(202);
    await expect
      .poll(
        async () =>
          (await (await page.request.get(`${lab}/runs/${control.id}`)).json())
            .status,
        { timeout: 30_000 },
      )
      .toBe("passed");
    await page
      .getByRole("button", {
        name: "New run from reviewed scenario",
        exact: true,
      })
      .click();
    await expect(
      page.getByRole("button", { name: "Approve and execute", exact: true }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Approve and execute", exact: true })
      .click();
    await expect(
      page.getByText("1 newly failed request outcomes", { exact: false }),
    ).toBeVisible({ timeout: 45_000 });
    const diagnosisResponse = page.waitForResponse(
      (response) =>
        response.url().endsWith("/interpret") &&
        response.request().method() === "POST",
      { timeout: 120_000 },
    );
    await page
      .getByRole("button", { name: "Diagnose measured results", exact: true })
      .click();
    const diagnosed = await diagnosisResponse;
    expect(diagnosed.status(), await diagnosed.text()).toBe(200);
    const interpretation = (await diagnosed.json()).interpretation;
    expect(interpretation.findings.length).toBeGreaterThan(0);
    await expect(
      page.getByRole("button", {
        name: "Diagnose measured results",
        exact: true,
      }),
    ).toBeEnabled({ timeout: 120_000 });
    await page
      .getByRole("button", { name: "diagnostics", exact: true })
      .click();
    await expect(
      page.getByRole("heading", {
        name: "AI diagnostic inferences",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByText(interpretation.findings[0].observation, { exact: true }),
    ).toBeVisible();
    await page.screenshot({
      path: "test-results-preview/running-backend-regression.png",
      fullPage: true,
    });
    await page.setViewportSize({ width: 820, height: 1050 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      ),
    ).toBe(false);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: "test-results-preview/running-backend-mobile.png",
      fullPage: true,
    });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth > innerWidth,
      ),
    ).toBe(false);
    const a11y = await new AxeBuilder({ page })
      .include('section[aria-labelledby="backend-testing-title"]')
      .analyze();
    expect(a11y.violations).toEqual([]);
    const latest = await (await page.request.get(`${lab}/runs`)).json();
    const failed = await (
      await page.request.get(`${lab}/runs/${latest.items[0].id}`)
    ).json();
    expect(failed.status).toBe("failed");
    expect(failed.comparison.regressions).toHaveLength(1);
    expect(failed.interpretation.findings.length).toBeGreaterThan(0);
    expect(JSON.stringify(failed)).not.toContain("disposable-primary-token");
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("button", {
        name: "New run from reviewed scenario",
        exact: true,
      })
      .click();
    await page
      .getByRole("button", { name: "Edit scenario", exact: true })
      .click();
    await page
      .getByLabel("Scenario title", { exact: true })
      .fill("Measure bounded slow API latency");
    await page.getByLabel("Path", { exact: true }).fill("/slow");
    await page
      .getByRole("button", { name: "Save reviewed scenario", exact: true })
      .click();
    await page.getByLabel("GET/HEAD repetitions", { exact: true }).fill("3");
    await page
      .getByRole("combobox", { name: "Regression baseline", exact: true })
      .selectOption("");
    await page.getByLabel("Approve this controlled load execution.").check();
    await page
      .getByRole("button", { name: "Approve and execute", exact: true })
      .click();
    await expect(
      page.getByRole("button", {
        name: "Diagnose measured results",
        exact: true,
      }),
    ).toBeVisible({ timeout: 45_000 });
    const loadRows = await (await page.request.get(`${lab}/runs`)).json();
    const loaded = await (
      await page.request.get(`${lab}/runs/${loadRows.items[0].id}`)
    ).json();
    expect(loaded.status).toBe("passed");
    expect(loaded.evidence).toHaveLength(3);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: "test-results-preview/running-backend-load.png",
      fullPage: true,
    });
    const frames = await page.evaluate(async () => {
      const spans: number[] = [];
      let previous = performance.now();
      for (let i = 0; i < 120; i++)
        await new Promise<void>((resolve) =>
          requestAnimationFrame((now) => {
            spans.push(now - previous);
            previous = now;
            resolve();
          }),
        );
      return {
        frame_intervals_ms: spans,
        dom_nodes: document.querySelectorAll("*").length,
        user_agent: navigator.userAgent,
        viewport: {
          width: innerWidth,
          height: innerHeight,
          device_scale_factor: devicePixelRatio,
        },
        sample_state:
          "completed three-request experiment; idle rendering sample",
      };
    });
    await page
      .getByRole("button", {
        name: "New run from reviewed scenario",
        exact: true,
      })
      .click();
    await page.getByLabel("GET/HEAD repetitions", { exact: true }).fill("5");
    await expect(
      page.getByLabel("Approve this controlled load execution."),
    ).not.toBeChecked();
    await page.getByLabel("Approve this controlled load execution.").check();
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page
      .getByRole("button", { name: "Approve and execute", exact: true })
      .click();
    const activeConnector = page
      .locator(
        '[aria-label="Measured API workflow"][data-running="true"] button i',
      )
      .first();
    await expect(activeConnector).toHaveCSS("animation-name", "none");
    const cancel = page.getByRole("button", {
      name: "Cancel experiment",
      exact: true,
    });
    await cancel.focus();
    await expect(cancel).toBeFocused();
    await cancel.press("Enter");
    await expect
      .poll(
        async () => {
          const result = await (await page.request.get(`${lab}/runs`)).json();
          return result.items[0].status;
        },
        { timeout: 30_000 },
      )
      .toBe("cancelled");
    await writeFile(
      "test-results-preview/backend-evidence.json",
      JSON.stringify(
        {
          baseline,
          failed,
          loaded,
          frames,
          hardware: {
            cpu_model: cpus()[0]?.model,
            logical_cpus: cpus().length,
            memory_bytes: totalmem(),
            platform: platform(),
            release: release(),
          },
          automated_accessibility: {
            axe_violations: a11y.violations.length,
            reduced_motion_active_connector: "none",
            keyboard_cancellation: true,
            tablet_mobile_overflow: false,
          },
        },
        null,
        2,
      ),
    );
  } finally {
    const stopped = await page.request
      .post(`${preview}/runs/${sourceRun.id}/stop`, {
        data: { version_id: fixture.version },
        timeout: 15_000,
      })
      .catch(() => null);
    if (test.info().status === test.info().expectedStatus)
      expect(stopped?.ok()).toBe(true);
  }
});
