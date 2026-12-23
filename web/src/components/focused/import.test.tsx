import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import type { ImportRun, Project } from "@/lib/api/types";
import { baseRoutes, fixture, mockApi, navigation, renderPage } from "@/test/utils";

import { FocusedImport } from "./import";
import { githubRepository, selectFolder } from "./import-source";

vi.mock("next/navigation", async () => (await import("@/test/utils")).navigationMock());

const project = fixture<Project>("platform_project");
const org = `platform/organizations/${project.organization_id}/projects`;
const base = `v1/projects/${project.id}/repository`;
const pending = { ...fixture<ImportRun>("acquisition_pending"), project_id: project.id };
const complete = { ...fixture<ImportRun>("acquisition_completed"), id: pending.id, project_id: project.id };
const routes = () => ({
  ...baseRoutes(),
  [`GET ${org}`]: [],
  [`POST ${org}`]: project,
  [`GET ${base}/acquisition/capabilities`]: fixture("acquisition_capabilities"),
});

beforeEach(() => {
  navigation.pathname = "/import";
  navigation.search = new URLSearchParams();
  navigation.replace.mockReset();
});

it("creates a project and submits a server-verified immutable GitHub commit", async () => {
  const commit = "3".repeat(40);
  const { calls } = mockApi({
    ...routes(),
    [`POST ${base}/acquisition/preview`]: { verified: true, url: "https://github.com/example/study", commit_sha: commit },
    [`POST ${base}/imports/github`]: complete,
    [`GET ${base}/imports/${pending.id}`]: complete,
  });
  const user = userEvent.setup();
  renderPage(<FocusedImport />);
  await user.type(await screen.findByRole("textbox", { name: "GitHub repository URL" }), "https://github.com/example/study");
  await user.click(screen.getByRole("button", { name: "Import and analyze" }));
  const guide = await screen.findByRole("link", { name: "Open project guide" });
  expect(guide).toHaveAttribute("href", `/projects/${project.id}/guide?version=${complete.snapshot_id}&analysis=${complete.analysis_id}`);
  expect(calls.find((call) => call.path === `${base}/imports/github`)?.body).toMatchObject({ expected_commit_sha: commit });
  expect(navigation.replace).toHaveBeenCalledWith(`/import?project=${project.id}&run=${pending.id}`, { scroll: false });
});

it("reuses the created project and request key when an archive submission is ambiguous", async () => {
  let uploads = 0;
  const { calls } = mockApi({
    ...routes(),
    [`POST ${base}/imports/archive`]: () => {
      uploads++;
      return uploads === 1 ? Response.json({}, { status: 503 }) : pending;
    },
    [`GET ${base}/imports/${pending.id}`]: pending,
  });
  const user = userEvent.setup();
  renderPage(<FocusedImport />);
  await user.click(await screen.findByRole("radio", { name: "ZIP archive" }));
  await user.upload(screen.getByLabelText("Choose ZIP archive"), new File(["PK source"], "study.zip", { type: "application/zip" }));
  await user.click(screen.getByRole("button", { name: "Import and analyze" }));
  await user.click(await screen.findByRole("button", { name: "Retry import" }));
  expect(await screen.findByRole("heading", { name: "Reading your source" })).toBeInTheDocument();
  const submissions = calls.filter((call) => call.path === `${base}/imports/archive`);
  expect(submissions).toHaveLength(2);
  expect(submissions[0]?.headers["idempotency-key"]).toMatch(/^[a-f\d-]{36}$/);
  expect(submissions[1]?.headers["idempotency-key"]).toBe(submissions[0]?.headers["idempotency-key"]);
  expect(calls.filter((call) => call.method === "POST" && call.path === org)).toHaveLength(1);
});

it("resumes status from the import link and confirms cancellation with the worker", async () => {
  navigation.search = new URLSearchParams({ project: project.id, run: pending.id });
  const cancelled = { ...pending, status: "cancelled" };
  let stopped = false;
  const { calls } = mockApi({
    ...routes(),
    [`GET ${base}/imports/${pending.id}`]: () => stopped ? cancelled : pending,
    [`POST ${base}/imports/${pending.id}/cancel`]: () => { stopped = true; return cancelled; },
  });
  const user = userEvent.setup();
  renderPage(<FocusedImport />);
  await user.click(await screen.findByRole("button", { name: "Cancel import" }));
  expect(calls.some((call) => call.method === "POST")).toBe(false);
  await user.click(screen.getByRole("button", { name: "Stop import" }));
  await waitFor(() => expect(screen.getByRole("heading", { name: "Import cancelled" })).toBeInTheDocument());
  expect(screen.queryByRole("link", { name: "Open project guide" })).not.toBeInTheDocument();
});

it("restricts GitHub URLs and excludes common secrets from folder bundles", () => {
  expect(githubRepository("https://github.com/owner/repo.git/")).toBe("https://github.com/owner/repo");
  expect(() => githubRepository("https://example.com/repo")).toThrow(/GitHub repository URL/);
  expect(() => githubRepository("https://github.com/owner/..")).toThrow(/GitHub repository URL/);
  const file = (name: string) => new File(["source"], name);
  const files = [file(".env"), file(".env.example"), file("id_rsa"), file("main.py")];
  Object.defineProperty(files[3], "webkitRelativePath", { value: "study/main.py" });
  expect(selectFolder(files).map((item) => item.name)).toEqual([".env.example", "main.py"]);
});


