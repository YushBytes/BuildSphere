import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { baseRoutes, fixture, mockApi, navigation, renderPage } from "@/test/utils";
import type { Understanding } from "@/lib/api/understanding";
import { sceneFromGraph } from "@/lib/observatory/scene";
import { FocusedUnderstanding } from "./understand";
import { branches } from "./understand-map";

vi.mock("next/navigation", async () => (await import("@/test/utils")).navigationMock());

const project = "32acf7c5-aa3d-4da9-8d53-d96a90a11477";
const view = fixture<Understanding>("understanding");
const scope = { project, version: view.version_id, analysis: view.analysis_id };
const repo = `v1/projects/${project}/repository`;
const root = `${repo}/snapshots/${scope.version}/analyses/${scope.analysis}`;
const item = fixture("understanding_evidence");
function mount(extra = {}) {
  const api = mockApi({
    ...baseRoutes(),
    [`GET ${repo}/snapshots`]: fixture("understanding_snapshots"),
    [`GET ${repo}/snapshots/${scope.version}/context`]: fixture("understanding_context"),
    [`GET ${root}/understanding`]: view,
    [`GET ${root}/semantic`]: fixture("understanding_semantic"),
    [`GET ${root}/evidence/${item.symbol_id}`]: item,
    [`GET ${repo}/local-ai`]: { available:true },
    [`POST platform/projects/${project}/visit`]: { recorded: true },
    ...extra,
  });
  renderPage(<FocusedUnderstanding projectId={project} />);
  return api;
}
beforeEach(() => {
  vi.unstubAllGlobals();
  navigation.search = new URLSearchParams({ version: scope.version, analysis: scope.analysis });
});

describe("focused project guide", () => {
  it("opens scoped evidence without running an imported project or requesting AI generation", async () => {
    const api = mount();
    const user = userEvent.setup();
    await user.click(await screen.findByText("README.md", {selector:"summary"}));
    expect(await screen.findByText(/# Shop/)).toBeVisible();
    expect(api.calls.filter(c => c.method === "POST").every(c => c.path.endsWith("/visit"))).toBe(true);
  });
  it("keeps the requested immutable analysis when selecting a feature", async () => {
    const user = userEvent.setup();
    const api = mount();
    const target = view.topics.find(t => t.category === "feature")!;
    await user.click(await screen.findByRole("button",{name:target.title}));
    expect(screen.getByRole("heading",{name:target.title}).parentElement).toHaveFocus();
    await user.click(screen.getByRole("button",{name:"Explore connections →"}));
    await waitFor(() => expect(api.calls.some(c => c.path.startsWith(root + "/semantic?focus=" + target.evidence[0]?.symbol_id))).toBe(true));
  });
  it("sends a custom question only for the chosen analysis and clears it on topic change", async () => {
    const api = mount({[`POST ${repo}/explanations`]: {id:"invalid",version_id:"other"}});
    const user = userEvent.setup();
    const input = await screen.findByLabelText("Question about the selected source");
    await user.type(input, "What are its limitations?{Enter}");
    await screen.findByRole("alert");
    expect(api.calls.find(c => c.path.endsWith("/explanations"))?.body).toMatchObject({
      version_id:scope.version, analysis_id:scope.analysis, question:"What are its limitations?",
    });
    const feature = view.topics.find(t => t.category === "feature")!;
    await user.click(screen.getByRole("button",{name:feature.title}));
    expect(await screen.findByLabelText("Question about the selected source")).toHaveValue("");
  });
  it("rejects a report swapped between versions", async () => {
    mount({[`GET ${root}/understanding`]: {...view, version_id:"other"}});
    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to verify");
    expect(screen.queryByText("Test Project")).not.toBeInTheDocument();
  });
  it("blocks mismatched AI answers and requests explanations only on demand", async () => {
    const api = mount({[`POST ${repo}/explanations`]: { id:"wrong",version_id:"other",analysis_id:scope.analysis }});
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button",{name:"Explain with local AI"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not verify");
    expect(api.calls.filter(c => c.path.endsWith("/explanations"))).toHaveLength(1);
    expect(api.calls.find(c => c.path.endsWith("/explanations"))?.body).toMatchObject({
      version_id:scope.version,analysis_id:scope.analysis,level:"beginner",purpose:"overview",
    });
  });
  it("shows only claims with citations matching the selected project and snapshot", async () => {
    const answer = {
      id:"local", status:"completed", version_id:scope.version, analysis_id:scope.analysis,
      result:{
        model:"Local model", uncertainty:"Static only",
        evidence:[item,{...item,id:"stale",version_id:"wrong"}],
        claims:[
          { id:"one", text:"Documented shop", evidence_ids:[item.id], category:"ai_inferred" },
          { id:"two", text:"Wrong claim", evidence_ids:["stale"], category:"ai_inferred" },
        ],
      },
    };
    mount({[`POST ${repo}/explanations`]: answer,[`GET ${repo}/explanations/local`]:answer});
    await userEvent.click(await screen.findByRole("button",{name:"Explain with local AI"}));
    expect(await screen.findByText("Documented shop")).toBeVisible();
    expect(screen.queryByText("Wrong claim")).not.toBeInTheDocument();
    expect(screen.getByText(/Claim withheld/)).toBeVisible();
  });
  it("keeps incoming and outgoing edges distinct even across a cycle", () => {
    const graph = sceneFromGraph(fixture("understanding_semantic"),scope)!;
    const first = graph.edges[0]!;
    const cycle = {...first,from:first.to,to:first.from,id:"other"};
    expect(branches(graph.nodes,[first,cycle],first.from).map(e => e.incoming)).toEqual([false,true]);
  });
});
