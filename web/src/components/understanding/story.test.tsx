import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { UnderstandingStory } from "./story";
import { UnderstandingExperience } from "./experience";
import { Observatory } from "@/components/observatory/observatory";
import { sceneFromGraph } from "@/lib/observatory/scene";
import type { Understanding } from "@/lib/api/understanding";
import { baseRoutes, fixture, mockApi, navigation, renderPage } from "@/test/utils";

vi.mock("next/navigation", async () => (await import("@/test/utils")).navigationMock());
vi.mock("next/dynamic", () => ({ default: (_loader: unknown, options: { loading: () => React.ReactNode }) => options.loading }));

const P = "11111111-2222-4333-8444-555555555555";
const view = () => fixture<Understanding>("understanding");
const root = () => `v1/projects/${P}/repository/snapshots/${view().version_id}/analyses/${view().analysis_id}`;
const workspace = (focus: string, context: { level: string; purpose: string }) =>
  <div data-testid="teaching-workspace">{focus} {context.level} {context.purpose}</div>;

beforeEach(() => { vi.unstubAllGlobals(); localStorage.clear(); navigation.params = { projectId: P }; navigation.search = new URLSearchParams(); });

function renderStory(learning = false, data = view()) {
  const api = mockApi({ ...baseRoutes(), [`GET ${root()}/understanding`]: data,
    [`GET ${root()}/understanding/check`]: fixture("understanding_check"),
    [`POST ${root()}/understanding/check`]: fixture("understanding_check_answer") });
  const rendered = renderPage(<UnderstandingStory project={P} version={view().version_id} analysis={view().analysis_id}
    learning={learning} renderWorkspace={workspace} />);
  return { ...api, ...rendered };
}

describe("source-backed understanding and learning", () => {
  it("renders clean Observatory loading text and honest full-graph excerpt size", () => {
    const scene = sceneFromGraph(fixture("understanding_semantic"), { project: P, version: view().version_id, analysis: view().analysis_id });
    expect(scene).not.toBeNull();
    renderPage(<Observatory scene={scene!} selected={scene!.nodes[0]!.id} onSelect={() => {}} />);
    expect(screen.getByText("Preparing the 3D view...")).toBeVisible();
    expect(screen.getByText(new RegExp(`Excerpt of ${view().counts.graph_nodes} stored entities`))).toBeVisible();
    expect(document.body.textContent).not.toMatch(/â€¦|Â·/);
  });
  it("loads the exact version and does not automatically request model generation", async () => {
    const api = renderStory();
    expect(await screen.findByRole("heading", { name: "What this project does" })).toBeVisible();
    expect(screen.getByTestId("teaching-workspace")).toHaveTextContent(view().topics[0]!.evidence[0]!.symbol_id);
    expect(screen.getByText(/The scene is a bounded excerpt/)).toBeVisible();
    expect(api.calls.some(call => call.path.includes("/explanations"))).toBe(false);
    expect(api.calls.some(call => call.path.includes(view().version_id))).toBe(true);
  });

  it("changes explanation tasks while preserving the same source identity", async () => {
    renderStory();
    await screen.findByRole("heading", { name: "What this project does" });
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Explanation depth"), "developer");
    expect(screen.getByRole("heading", { name: "Follow the implementation" })).toBeVisible();
    expect(screen.getByTestId("teaching-workspace")).toHaveTextContent("developer");
    await user.selectOptions(screen.getByLabelText("Explanation depth"), "advanced");
    expect(screen.getByRole("heading", { name: "Examine the boundaries" })).toBeVisible();
    expect(screen.getByTestId("teaching-workspace")).toHaveTextContent(view().topics[0]!.evidence[0]!.symbol_id);
  });

  it("selects supported pathways and retains an explicit unknown step", async () => {
    renderStory(); await screen.findByRole("heading", { name: "What this project does" });
    await userEvent.click(screen.getByRole("button", { name: "Features & pathways" }));
    expect(await screen.findByRole("heading", { name: "Explanatory pathway" })).toBeVisible();
    const steps = view().topics.find(topic => topic.category === "feature")!.steps;
    const last = steps.at(-1)!;
    await userEvent.click(screen.getByRole("button", { name: new RegExp(last.title) }));
    expect(within(screen.getByRole("region", { name: "Selected explanation step" })).getByText(last.explanation)).toBeVisible();
    expect(screen.getByText(/Ordering guides study/)).toBeVisible();
  });

  it("persists review and resume for the current identity and analysis without asserting mastery", async () => {
    const first = renderStory(true); await screen.findByRole("heading", { name: "What this project does" });
    await userEvent.click(screen.getByRole("button", { name: "Mark reviewed" }));
    expect(screen.getByRole("button", { name: "Mark unread" })).toBeVisible();
    expect(screen.getByText(/They do not prove understanding/)).toBeVisible();
    first.unmount(); renderStory(true);
    expect(await screen.findByRole("button", { name: "Mark unread" })).toBeVisible();
  });

  it("checks optional practice through the backend and shows verified source feedback", async () => {
    const api = renderStory(true); await screen.findByRole("heading", { name: "What this project does" });
    await userEvent.click(screen.getByRole("button", { name: "Check your understanding" }));
    const question = fixture<{ options: { id: string; label: string }[] }>("understanding_check");
    const correct = question.options.find(option => option.label === "README.md")!;
    await userEvent.click(await within(screen.getByRole("region", { name: "Optional comprehension check" })).findByRole("button", { name: correct.label }));
    expect(await screen.findByText(/Correct source location/)).toBeVisible();
    expect(api.calls.find(call => call.method === "POST")?.body).toEqual({ topic_id: "overview", answer: correct.id });
  });

  it("does not render a mismatched understanding response", async () => {
    renderStory(false, { ...view(), version_id: "another-source" });
    expect(await screen.findByRole("alert")).toHaveTextContent("another source version");
    expect(screen.queryByTestId("teaching-workspace")).not.toBeInTheDocument();
  });

  it("does not fall back to the latest source for an invalid explicit version", async () => {
    navigation.search = new URLSearchParams({ version: "forged-version" });
    const api = mockApi({ ...baseRoutes(), [`GET v1/projects/${P}/repository/snapshots`]: fixture("understanding_snapshots") });
    renderPage(<UnderstandingExperience />);
    expect(await screen.findByRole("alert")).toHaveTextContent("another version has not been substituted");
    await waitFor(() => expect(api.calls.some(call => call.path.endsWith("/context"))).toBe(false));
    expect(screen.queryByTestId("teaching-workspace")).not.toBeInTheDocument();
  });
  it("keeps the learning destination when resolving a source version and recording resume", async () => {
    const data = view();
    navigation.replace.mockReset();
    const api = mockApi({ ...baseRoutes(), [`GET v1/projects/${P}/repository/snapshots`]: fixture("understanding_snapshots"),
      [`GET v1/projects/${P}/repository/snapshots/${data.version_id}/context`]: fixture("understanding_context"),
      [`POST platform/projects/${P}/visit`]: { recorded: true },
      [`GET ${root()}/understanding`]: data,
      [`GET ${root()}/semantic`]: fixture("understanding_semantic"),
      [`GET v1/projects/${P}/repository/local-ai`]: { available: false },
    });
    renderPage(<UnderstandingExperience learning />);
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith(`/projects/${P}/learn?version=${data.version_id}`, { scroll: false }));
    await waitFor(() => expect(api.calls.find(call => call.method === "POST")?.body).toMatchObject({ tool: "learn", version_id: data.version_id }));
  });
});
