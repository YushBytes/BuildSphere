import { readFile, writeFile } from "node:fs/promises";
import { cpus, platform } from "node:os";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("correlates actual source, browser, HTTP and runtime evidence without promoting hypotheses", async ({
  page,
}) => {
  test.setTimeout(660_000);
  page.setDefaultTimeout(20_000);
  const fixture = JSON.parse(
    await readFile("test-results-preview/insights-fixture.json", "utf8"),
  );
  await page.request.post("/api/session", { data: { userId: fixture.user } });
  const base = `/api/bs/v1/projects/${fixture.project}`;
  const preview = `${base}/preview`;
  const started = await page.request.post(`${preview}/runs`, {
    data: { version_id: fixture.version },
  });
  expect(started.status(), await started.text()).toBe(202);
  const runtime = await started.json();
  const receipts: Record<string, unknown> = {};
  const invoke = async (
    method: "get" | "post" | "put",
    path: string,
    data?: unknown,
  ) => {
    const response = await page.request[method](base + path, {
      data,
      timeout: 160_000,
    });
    expect(
      response.ok(),
      `${method} ${path}: ${await response.text()}`,
    ).toBeTruthy();
    return response.json();
  };
  const settled = async (
    path: string,
    statuses: string[],
    timeout = 90_000,
  ) => {
    let row = await invoke("get", path);
    await expect
      .poll(
        async () => {
          row = await invoke("get", path);
          if (row.status === "failed" && !statuses.includes("failed")) {
            throw new Error(`${path} failed: ${row.reason || "no reason returned"}`);
          }
          return statuses.includes(row.status);
        },
        {
          timeout,
          intervals: [500, 1000, 2000],
          message: `Waiting for ${path}: ${statuses.join("/")}`,
        },
      )
      .toBe(true);
    return row;
  };
  const target = {
    kind: "preview",
    authorized: true,
    version_id: fixture.version,
    preview_run_id: runtime.id,
    allowed_paths: ["/health", "/control"],
    allowed_methods: ["GET", "POST"],
    disposable_mutations: true,
  };
  const request = (path = "/health", method = "GET", body: unknown = null) => ({
    title:
      path === "/health"
        ? "Validate expected healthy state"
        : "Change owned disposable state",
    method,
    path,
    identity: "none",
    body,
    expected_status: 200,
    category: "contract",
    assertions: [
      {
        kind: "json_equals",
        pointer: path === "/health" ? "/status" : "/changed",
        expected: path === "/health" ? "ok" : true,
        schema_value: {},
      },
    ],
  });
  const execute = async (steps: unknown[]) => {
    const row = await invoke("post", "/backend-testing/runs", {
      target,
      goal: "Verify a controlled service contract with explicit equality assertions.",
      plan: { title: "Reviewed controlled service expectations", steps },
    });
    const draft = await settled(`/backend-testing/runs/${row.id}`, ["review"]);
    await invoke("post", `/backend-testing/runs/${row.id}/execute`, {
      approve_plan: true,
      plan_hash: draft.plan_hash,
    });
    return settled(`/backend-testing/runs/${row.id}`, [
      "passed",
      "failed",
      "cancelled",
    ]);
  };
  try {
    await expect
      .poll(async () => (await invoke("get", "/preview/runs/current")).stage, {
        timeout: 60_000,
      })
      .toBe("running");
    expect(
      (await execute([request("/control", "POST", { broken: false })])).status,
    ).toBe("passed");
    const healthy = await execute([request()]);
    expect(healthy.status).toBe("passed");
    expect(
      (await execute([request("/control", "POST", { broken: true })])).status,
    ).toBe("passed");
    const failed = await execute([request()]);
    expect(failed.status).toBe("failed");
    receipts.api = { healthy, failed };

    const browser = await invoke("post", "/user-testing/plans", {
      target: {
        kind: "preview",
        authorized: true,
        version_id: fixture.version,
        preview_run_id: runtime.id,
        allow_disposable_mutations: true,
        viewport: "mobile",
      },
      goal: "A simulated visitor presses Check service and expects Service healthy.",
    });
    const draft = await settled(
      `/user-testing/sessions/${browser.id}`,
      ["review"],
      150_000,
    );
    expect(draft.status).toBe("review");
    expect(draft.proposal.provider).toBe("ollama");
    const edited = await invoke(
      "put",
      `/user-testing/sessions/${browser.id}/plan`,
      {
        ...draft.plan,
        steps: [
          {
            title: "Read service status",
            action: "press",
            role: "button",
            name: "Check service",
            value: "Enter",
            assertion: "text_visible",
            expected: "Service healthy",
          },
        ],
      },
    );
    await invoke("post", `/user-testing/sessions/${browser.id}/execute`, {
      approve_plan: true,
      plan_hash: edited.plan_hash,
    });
    const measured = await settled(`/user-testing/sessions/${browser.id}`, [
      "passed",
      "failed",
      "cancelled",
    ]);
    expect(measured.status).toBe("failed");
    expect(
      measured.evidence.some(
        (entry: { structured_artifact_id?: string; assertion?: boolean }) =>
          entry.structured_artifact_id && entry.assertion === false,
      ),
    ).toBeTruthy();
    receipts.browser = measured;

    // Real curated checks, approved before execution. No recovery/source repair is requested.
    const quality = await invoke("post", "/quality/runs", {
      snapshot_id: fixture.version,
      profile: "quick",
    });
    await expect
      .poll(
        async () => (await invoke("get", `/quality/runs/${quality.id}`)).status,
        { timeout: 100_000 },
      )
      .toBe("awaiting_approval");
    const qualityPlan = await invoke("get", `/quality/runs/${quality.id}/plan`);
    await invoke("post", `/quality/runs/${quality.id}/approval`, {
      decision: "approved",
      plan_sha256: qualityPlan.plan_sha256,
    });
    await expect
      .poll(
        async () => (await invoke("get", `/quality/runs/${quality.id}`)).status,
        { timeout: 120_000 },
      )
      .toBe("completed");
    receipts.quality = await invoke("get", `/quality/runs/${quality.id}/gate`);

    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`/projects/${fixture.project}/insights`);
    await page.getByText("Verification scope", { exact: true }).click();
    await page.getByLabel("Capture current redacted runtime logs").check();
    await page.getByText("Verification scope", { exact: true }).click();
    const captureResponse = page.waitForResponse(
      (response) =>
        response.url().endsWith("/insights/reviews") &&
        response.request().method() === "POST",
    );
    const start = Date.now();
    await page
      .getByRole("button", { name: "Build Insights", exact: true })
      .click();
    const captured = await (await captureResponse).json();
    const captureMs = Date.now() - start;
    expect(captured.evidence.length).toBeGreaterThan(8);
    expect(
      new Set(
        captured.evidence.map((entry: { feature: string }) => entry.feature),
      ),
    ).toEqual(new Set(["source", "api", "browser", "runtime", "quality"]));
    const mixed = captured.findings.find(
      (finding: { state: string }) => finding.state === "contradictory",
    );
    expect(mixed).toBeTruthy();
    expect(
      captured.relationships.some((edge: { kind: string }) =>
        edge.kind.startsWith("same observed resource"),
      ),
    ).toBeTruthy();
    await page
      .getByRole("button", {
        name: new RegExp(mixed.title.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
      })
      .first()
      .click();
    const interpretation = page.waitForResponse(
      (response) => response.url().endsWith(`/findings/${mixed.id}/interpret`),
      { timeout: 170_000 },
    );
    await page
      .getByRole("button", { name: "Explain with local AI", exact: true })
      .click();
    const interpretedResponse = await interpretation;
    expect(
      interpretedResponse.ok(),
      await interpretedResponse.text(),
    ).toBeTruthy();
    const interpreted = await interpretedResponse.json();
    const inference = interpreted.findings.find(
      (finding: { id: string }) => finding.id === mixed.id,
    ).inference;
    expect(inference.provider).toBe("ollama");
    expect(inference.root_cause_verified).toBe(false);
    expect(
      inference.evidence_ids.every((id: string) =>
        captured.evidence.some((e: { id: string }) => e.id === id),
      ),
    ).toBeTruthy();
    receipts.insights = {
      captured,
      interpreted,
      capture_ms: captureMs,
      capture_and_inference_wall_ms: Date.now() - start,
    };
    await expect(
      page.getByRole("region", { name: "Interactive evidence map" }),
    ).toBeVisible();
    await page.screenshot({
      path: "test-results-preview/running-insights-desktop.png",
      fullPage: true,
    });

    await page
      .getByRole("button", { name: "Prepare coding-agent prompt", exact: true })
      .click();
    const prompt = page.getByRole("textbox", {
      name: "Coding-agent improvement prompt",
    });
    await expect(prompt).toHaveValue(new RegExp(fixture.version));
    expect(await prompt.getAttribute("readonly")).not.toBeNull();
    await page.screenshot({
      path: "test-results-preview/running-insights-prompt.png",
      fullPage: true,
    });
    await page.getByRole("button", { name: "Readiness", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Evidence-based readiness" }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Unverified release requirements" }),
    ).toBeVisible();
    await page.screenshot({
      path: "test-results-preview/running-insights-readiness.png",
      fullPage: true,
    });

    const evidence = captured.evidence.find(
      (entry: { feature: string }) => entry.feature === "api",
    );
    const inspected = await invoke(
      "get",
      `/insights/reviews/${captured.id}/evidence/${evidence.id}`,
    );
    expect(inspected.proof.sha256).toBe(evidence.proof.sha256);
    await page
      .getByRole("region", { name: "Interactive evidence map" })
      .getByRole("button", { name: /^api\s/ })
      .first()
      .focus();
    await page.keyboard.press("Enter");
    await expect(
      page.getByRole("link", { name: /Open original/ }),
    ).toBeVisible();

    await page.setViewportSize({ width: 820, height: 1080 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    const accessibility = await new AxeBuilder({ page })
      .include("main")
      .analyze();
    expect(accessibility.violations).toEqual([]);
    await page.screenshot({
      path: "test-results-preview/running-insights-mobile.png",
      fullPage: true,
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByRole("button", { name: "Finding", exact: true }).click();
    await page
      .getByRole("link", { name: "Generate revalidation in Backend Lab" })
      .click();
    await page
      .getByRole("button", { name: "Use Insights revalidation context" })
      .click();
    await expect(
      page.getByLabel(
        "I authorize these target paths, methods and selected credentials.",
      ),
    ).not.toBeChecked();
    await expect(
      page.getByLabel("Testing goal", { exact: true }),
    ).not.toHaveValue("");
    receipts.handoff_fresh_authorization_required = true;
    await page
      .getByLabel(
        "I authorize these target paths, methods and selected credentials.",
      )
      .check();
    const generatedScenario = page.waitForResponse(
      (response) =>
        response.url().endsWith("/backend-testing/runs") &&
        response.request().method() === "POST",
      { timeout: 170_000 },
    );
    await page
      .getByRole("button", { name: "Generate AI scenario", exact: true })
      .click();
    const generatedResponse = await generatedScenario;
    expect(generatedResponse.ok(), await generatedResponse.text()).toBeTruthy();
    const generatedRow = await generatedResponse.json();
    const generated = await settled(
      `/backend-testing/runs/${generatedRow.id}`,
      ["review"],
      150_000,
    );
    expect(generated.status).toBe("review");
    expect(generated.proposal.provider).toBe("ollama");
    expect(generated.evidence).toEqual([]);
    receipts.native_revalidation_scenario = generated;
    await page.goto(
      `/projects/${fixture.project}/insights?review=${captured.id}&finding=${mixed.id}`,
    );
    const storyResponse = page.waitForResponse(
      (response) => response.url().endsWith(`/reviews/${captured.id}/story`),
      { timeout: 170_000 },
    );
    await page
      .getByRole("button", { name: "Tell project story", exact: true })
      .click();
    const storyResult = await storyResponse;
    expect(storyResult.ok(), await storyResult.text()).toBeTruthy();
    const projectStory = (await storyResult.json()).story;
    expect(projectStory.provider).toBe("ollama");
    expect(projectStory.uncertainty).toBeTruthy();
    expect(projectStory.evidence_ids.every((id: string) => captured.evidence.some((entry: { id: string }) => entry.id === id))).toBe(true);
    receipts.project_story = projectStory;

    const again = await invoke("post", "/insights/reviews", {
      version_id: fixture.version,
      objective: "security",
      required: ["source", "api", "browser", "runtime"],
      capture_runtime_logs: true,
    });
    expect(
      again.findings.some((item: { id: string }) => item.id === mixed.id),
    ).toBe(true);
    expect(
      (await invoke("get", `/insights/findings/${mixed.id}/history`)).items
        .length,
    ).toBe(2);
    await expect(
      page.getByRole("region", { name: "Interactive evidence map" }),
    ).toBeVisible();
    const intervals = await page.evaluate(async () => {
      const values: number[] = [];
      let previous = performance.now();
      for (let i = 0; i < 120; i++)
        await new Promise<void>((resolve) =>
          requestAnimationFrame((now) => {
            values.push(now - previous);
            previous = now;
            resolve();
          }),
        );
      return values;
    });
    receipts.performance = {
      intervals_ms: intervals,
      hardware: { platform: platform(), cpu: cpus()[0]?.model },
      qualification:
        "120 idle frames on the browser host; not a universal device or production target.",
    };
    receipts.accessibility = {
      violations: accessibility.violations,
      viewport: "390x844",
      human_review: "unverified",
    };
  } finally {
    const stopped = await page.request.post(
      `${preview}/runs/${runtime.id}/stop`,
      { data: { version_id: fixture.version } },
    );
    expect(stopped.ok(), await stopped.text()).toBeTruthy();
    receipts.cleanup = await invoke("get", "/preview/runs/current");
    await writeFile(
      "test-results-preview/insights-evidence.json",
      JSON.stringify(receipts, null, 2),
    );
  }
});
