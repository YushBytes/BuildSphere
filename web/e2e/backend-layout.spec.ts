/** Captured-response layout regression only; real execution is tested in e2e-preview/backend.spec.ts. */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const fixture = (name: string) =>
  JSON.parse(
    readFileSync(
      join(__dirname, "../src/test/fixtures/api", `${name}.json`),
      "utf8",
    ),
  );
const captured = fixture("backend_testing");
const projectId = "11111111-2222-4333-8444-555555555555";

test("keeps captured backend evidence usable beside scoped controls at narrow widths", async ({
  page,
}, info) => {
  const row = { ...captured.run, project_id: projectId };
  const project = {
    ...fixture("platform_project"),
    id: projectId,
    name: "Captured backend pathways",
  };
  const organization = fixture("platform_organizations")[0].organization.id;
  const routes: Record<string, unknown> = {
    "platform/organizations": fixture("platform_organizations"),
    "platform/users/me": fixture("platform_me"),
    [`platform/organizations/${organization}/workspace`]: {
      ...fixture("workspace_portfolio"),
      items: fixture("workspace_portfolio").items.map(
        (item: Record<string, unknown>) => ({ ...item, project }),
      ),
    },
    [`platform/organizations/${organization}/projects`]: [project],
    [`platform/projects/${projectId}`]: project,
    [`platform/projects/${projectId}/workspace`]: {
      ...fixture("workspace_project"),
      project,
    },
    [`platform/projects/${projectId}/visit`]: { recorded: true },
    [`v1/projects/${projectId}/backend-testing/runs`]: { items: [row] },
    [`v1/projects/${projectId}/backend-testing/runs/${row.id}`]: row,
    [`v1/projects/${projectId}/backend-testing/runs/${row.id}/summary`]: {
      requests: row.evidence.length,
      samples: 1,
      median_ms: row.evidence[0].http_duration_ms,
      p95_ms: row.evidence[0].http_duration_ms,
    },
    [`v1/projects/${projectId}/repository/snapshots`]: {
      items: [{ id: row.target.version_id }],
    },
    [`v1/projects/${projectId}/repository/analyses`]: { items: [] },
    [`v1/projects/${projectId}/secrets`]: { items: [] },
    [`v1/projects/${projectId}/preview/runs/current`]: {
      id: row.target.preview_run_id,
      version_id: row.target.version_id,
      stage: "running",
    },
  };
  await page.route("**/api/bs/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace(
      "/api/bs/",
      "",
    );
    return path in routes
      ? route.fulfill({ json: routes[path] })
      : route.fulfill({
          status: 404,
          json: { detail: "Outside captured layout fixture" },
        });
  });
  await page.request.post("/api/session", {
    data: { userId: "295663f1-17ba-464b-aadf-d96ffe20dbdd" },
  });
  const viewports =
    info.project.name === "mobile"
      ? [{ width: 390, height: 844 }]
      : [
          { width: 1440, height: 1000 },
          { width: 1040, height: 900 },
          { width: 820, height: 1050 },
        ];
  for (const viewport of viewports) {
    await page.setViewportSize(viewport);
    await page.goto(`/projects/${projectId}/backend-testing`);
    await expect(
      page.getByRole("heading", { name: "Backend Testing Lab", exact: true }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "diagnostics", exact: true })
      .click();
    await expect(
      page.getByText(row.interpretation.findings[0].observation, {
        exact: true,
      }),
    ).toBeVisible();
    const dimensions = await page.evaluate(() => ({
      viewport: innerWidth,
      document: document.documentElement.scrollWidth,
      overflow: [...document.querySelectorAll("main *")]
        .filter(
          (element) => element.getBoundingClientRect().right > innerWidth + 1,
        )
        .slice(0, 8)
        .map((element) => ({
          tag: element.tagName,
          class: element.className,
          right: element.getBoundingClientRect().right,
        })),
    }));
    expect(dimensions.document, JSON.stringify(dimensions)).toBeLessThanOrEqual(
      dimensions.viewport,
    );
    await page.getByLabel("Approved paths", { exact: true }).fill("/health");
  }
});
