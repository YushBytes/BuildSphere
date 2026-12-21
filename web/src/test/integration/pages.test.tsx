/**
 * Page-level integration tests: real pages, real providers and API client, the backend replaced by responses captured
 * from the real backend (fixtures). Covers project creation, Intelligence, Project Intelligence, workflow inspection,
 * Quality findings, Recovery approval, Delivery review, deployment capability display and the Approval Center.
 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { baseRoutes, fixture, mockApi, navigation, renderPage } from "@/test/utils";

vi.mock("next/navigation", async () => (await import("@/test/utils")).navigationMock());

const P = "11111111-2222-4333-8444-555555555555";
const v1 = `v1/projects/${P}`;

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
});

beforeEach(() => {
  vi.unstubAllGlobals();
  navigation.params = { projectId: P };
  navigation.search = new URLSearchParams();
  navigation.push.mockReset();
  navigation.replace.mockReset();
  window.localStorage.clear();
});

function orgId(): string {
  return fixture<{ organization: { id: string } }[]>("platform_organizations")[0]?.organization.id ?? "";
}

describe("projects", () => {
  it("lists projects and filters them by search", async () => {
    const projects = fixture<Record<string, unknown>[]>("platform_projects");
    projects.push({ ...projects[0], id: "other", name: "Payments Service", slug: "payments", description: "Billing" });
    const original=fixture<{items:Record<string,unknown>[]}>("workspace_portfolio");
    mockApi({ ...baseRoutes(), [`GET platform/organizations/${orgId()}/workspace`]:()=>({
      ...original,
      items:projects.filter(p=>!navigation.search.get("q")||String(p.name).toLowerCase().includes(navigation.search.get("q")!)).map(p=>({...original.items[0],project:p})),
      total:navigation.search.get("q")?1:2,
    }) });
    const { default: ProjectsPage } = await import("@/app/(app)/projects/page");
    const view=renderPage(<ProjectsPage />);
    expect(await screen.findByText("Payments Service")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search projects"), "payments");
    await userEvent.click(screen.getByRole("button",{name:/^Search$/}));
    expect(navigation.replace).toHaveBeenCalledWith(expect.stringContaining("q=payments"),{scroll:false});
    navigation.search=new URLSearchParams("q=payments");
    const {Providers}=await import("@/components/providers");
    view.rerender(<Providers><ProjectsPage/></Providers>);
    expect(await screen.findByText("Payments Service")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(String(projects[0]?.name))).not.toBeInTheDocument());
    expect(screen.getByText("Payments Service")).toBeInTheDocument();
  });

  it("creates a project with the backend's exact contract and opens it", async () => {
    const created = { ...fixture<Record<string, unknown>>("platform_project"), id: "new-project" };
    const { calls } = mockApi({ ...baseRoutes(), [`POST platform/organizations/${orgId()}/projects`]: created, "GET platform/organizations": fixture("platform_organizations") });
    const { default: NewProjectPage } = await import("@/app/(app)/projects/new/page");
    renderPage(<NewProjectPage />);
    const name = await screen.findByLabelText(/^Name/);
    await userEvent.type(name, "Gym Booking");
    await userEvent.type(screen.getByLabelText("Description"), "Class booking for gym members");
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(navigation.push).toHaveBeenCalledWith("/projects/new-project"));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "Gym Booking", description: "Class booking for gym members" });
  });

  it("shows the backend's validation error instead of pretending success", async () => {
    mockApi({ ...baseRoutes(), [`POST platform/organizations/${orgId()}/projects`]: () => Response.json({ detail: "A project with this slug already exists." }, { status: 409 }) });
    const { default: NewProjectPage } = await import("@/app/(app)/projects/new/page");
    renderPage(<NewProjectPage />);
    await userEvent.type(await screen.findByLabelText(/^Name/), "Dup");
    await userEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByText("A project with this slug already exists.")).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();
  });
});

describe("Project X-Ray", () => {
  it("shows the analysis access error when the repository inventory is unavailable", async () => {
    mockApi({ ...baseRoutes(), [`GET ${v1}/repository/analyses`]: () => Response.json({ detail: "Access to this project was denied." }, { status: 403 }) });
    const { default: XRayPage } = await import("@/app/(app)/projects/[projectId]/xray/page");
    renderPage(<XRayPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Permission denied");
    expect(screen.queryByText("No analysed repository yet")).toBeNull();
  });
});

describe("Copilot answer rendering", () => {
  it("renders code while suppressing provider HTML and remote images", async () => {
    mockApi({...baseRoutes(), [`GET ${v1}/copilot/turns`]: [{
      id:"answer",question:"Explain the project.",status:"complete",provider:"recording",
      created_at:"2026-12-08T00:00:00Z",context:{project:"Test",page:"overview"},
      answer:'<img src="https://example.com/tracking.png">\n\n![tracking](https://example.com/image.png)\n\n```sh\necho safe\n```',
    }]});
    const {Copilot} = await import("@/components/copilot");
    const {container} = renderPage(<Copilot projectId={P} page="overview"/>);
    expect(await screen.findByText("echo safe")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });
});

describe("BuildSphere Intelligence", () => {
  function routes() {
    const spec = fixture<Record<string, unknown>>("intelligence_specification");
    const run = fixture<{ id: string; snapshot: { content_sha256: string; version: number } }>("intelligence_brief_run_waiting");
    return {
      run,
      routes: {
        ...baseRoutes(),
        [`GET ${v1}/intelligence`]: fixture("intelligence_overview"),
        [`GET ${v1}/runs`]: fixture("runs_page"),
        [`GET ${v1}/intelligence/brief-runs/${run.id}`]: run,
        [`GET ${v1}/intelligence/idea`]: fixture("intelligence_idea"),
        [`GET ${v1}/intelligence/artifacts/requirements`]: fixture("intelligence_artifact_requirements"),
        [`GET ${v1}/intelligence/artifacts/specification`]: { id: "s", kind: "specification", version: run.snapshot.version, schema_version: "1.1", idea_revision: 1, content_sha256: run.snapshot.content_sha256, generated_by: "system", created_at: "2026-12-05T15:42:05", content: spec },
        [`GET ${v1}/intelligence/clarifications`]: fixture("intelligence_clarifications"),
      } as Record<string, unknown>,
    };
  }

  it("shows each stage's real state and the provenance of generated requirements", async () => {
    mockApi(routes().routes);
    const { default: IntelligencePage } = await import("@/app/(app)/projects/[projectId]/intelligence/page");
    renderPage(<IntelligencePage />);
    expect(await screen.findByText("Revision 1")).toBeInTheDocument();
    expect(screen.getByText(/ready for approval/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /2\. Requirements/ }));
    expect(await screen.findByText("Book a class")).toBeInTheDocument();
    expect(screen.getAllByText("explicit").length).toBeGreaterThan(0);
    expect(screen.getByText(/Model-generated/)).toBeInTheDocument();
  });

  it("approves the Engineering Brief only after confirmation, bound to the exact snapshot hash", async () => {
    const { run, routes: r } = routes();
    const { calls } = mockApi({ ...r, [`POST ${v1}/intelligence/brief-runs/${run.id}/approval`]: { ...run, status: "completed", approval: "approved" } });
    const { default: IntelligencePage } = await import("@/app/(app)/projects/[projectId]/intelligence/page");
    renderPage(<IntelligencePage />);
    await userEvent.click(await screen.findByRole("button", { name: /8\. Engineering Brief/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Review and approve" }));
    const dialog = screen.getByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Approve snapshot" });
    expect(confirm).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("checkbox"));
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/approval"))).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ decision: "approved", content_sha256: run.snapshot.content_sha256 });
  });
});

describe("Project Intelligence", () => {
  it("shows the analysed snapshot and labels heuristic findings as indicators", async () => {
    const analyses = fixture<{ items: { id: string; snapshot_id: string }[] }>("repo_analyses");
    const a = analyses.items[0] as { id: string; snapshot_id: string };
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/repository/analyses`]: analyses,
      [`GET ${v1}/repository/imports`]: fixture("repo_imports"),
      [`GET ${v1}/repository/snapshots/${a.snapshot_id}`]: fixture("repo_snapshot"),
      [`GET ${v1}/repository/analyses/${a.id}/findings`]: fixture("repo_findings"),
    });
    const { default: RepositoryPage } = await import("@/app/(app)/projects/[projectId]/repository/page");
    renderPage(<RepositoryPage />);
    expect(await screen.findByRole("heading", { name: "Languages by source file" })).toBeInTheDocument();
    expect(screen.getByText("python")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /Risk indicators/ }));
    expect(await screen.findByText("Dynamic code execution")).toBeInTheDocument();
    expect(screen.getAllByText("static indicator, not confirmed").length).toBeGreaterThan(0);
  });
});

describe("workflow inspection", () => {
  it("shows tasks and the ordered event timeline from the real SSE stream", async () => {
    const run = fixture<{ id: string; tasks: { key: string }[] }>("run_detail");
    navigation.params = { projectId: P, runId: run.id };
    const events = fixture<{ body: string }>("run_events_raw");
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/runs/${run.id}`]: run,
      [`GET ${v1}/runs/${run.id}/events?after=0`]: () => new Response(events.body, { headers: { "content-type": "text/event-stream" } }),
    });
    const { default: RunPage } = await import("@/app/(app)/projects/[projectId]/workflows/[runId]/page");
    renderPage(<RunPage />);
    expect(await screen.findByRole("button", { name: run.tasks[0]?.key })).toBeInTheDocument();
    expect(await screen.findByText("RUN_CREATED")).toBeInTheDocument();
    expect(screen.getAllByText("TASK_SUCCEEDED").length).toBeGreaterThan(0);
  });

  it("does not offer generic controls for runs owned by a domain system", async () => {
    const run = { ...fixture<Record<string, unknown> & { id: string }>("run_detail"), status: "running", completed_at: null, managed_by: "delivery" };
    navigation.params = { projectId: P, runId: run.id };
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/runs/${run.id}`]: run,
      [`GET ${v1}/runs/${run.id}/events?after=0`]: () => new Response("", { headers: { "content-type": "text/event-stream" } }),
    });
    const { default: RunPage } = await import("@/app/(app)/projects/[projectId]/workflows/[runId]/page");
    renderPage(<RunPage />);
    expect(await screen.findByText("Managed by Delivery")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Cancel run/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Delivery" })).toHaveAttribute("href", `/projects/${P}/delivery`);
  });
});

describe("Quality Guardian", () => {
  it("shows the decided gate with its meaning, checks and findings without offering an override", async () => {
    const run = fixture<{ id: string }>("quality_run");
    navigation.params = { projectId: P, runId: run.id };
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/quality/runs/${run.id}`]: run,
      [`GET ${v1}/quality/runs/${run.id}/gate`]: fixture("quality_gate"),
      [`GET ${v1}/quality/runs/${run.id}/checks`]: fixture("quality_checks"),
      [`GET ${v1}/quality/runs/${run.id}/plan`]: fixture("quality_plan"),
      [`GET ${v1}/quality/runs/${run.id}/findings`]: { items: [{ id: "f1", fingerprint: "fp1", check_id: "lint", rule: "ruff.F401", title: "`os` imported but unused", severity: "low", state: "open", path: "app/core.py", line_start: 1 }], total: 1, limit: 50, offset: 0 },
    });
    const { default: QualityRunPage } = await import("@/app/(app)/projects/[projectId]/quality/[runId]/page");
    renderPage(<QualityRunPage />);
    expect(await screen.findByText(/Every required check ran conclusively/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /override/i })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /Checks/ }));
    expect(await screen.findByText("build")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Findings" }));
    expect(await screen.findByText("app/core.py:1")).toBeInTheDocument();
  });
});

describe("Recovery Engine", () => {
  it("approves a proposal only with confirmation, bound to the exact proposal hash", async () => {
    const rc = fixture<{ id: string; current_proposal_id: string; state: string }>("recovery_case_awaiting");
    const proposal = fixture<{ id: string; proposal_sha256: string; diffs: Record<string, string> }>("recovery_proposal");
    navigation.params = { projectId: P, caseId: rc.id };
    const { calls } = mockApi({
      ...baseRoutes(),
      [`GET ${v1}/recovery/cases/${rc.id}`]: rc,
      [`GET ${v1}/recovery/cases/${rc.id}/proposals/${rc.current_proposal_id}`]: proposal,
      [`GET ${v1}/recovery/cases/${rc.id}/events`]: fixture("recovery_events"),
      [`POST ${v1}/recovery/cases/${rc.id}/proposals/${rc.current_proposal_id}/approval`]: { state: "APPROVED" },
    });
    const { default: RecoveryCasePage } = await import("@/app/(app)/projects/[projectId]/recovery/[caseId]/page");
    renderPage(<RecoveryCasePage />);
    expect(await screen.findByText("Verified observations")).toBeInTheDocument();
    expect(screen.getByText("AI hypotheses")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Review and approve" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(proposal.proposal_sha256)).toBeInTheDocument();
    expect(within(dialog).getByText(Object.keys(proposal.diffs)[0] as string)).toBeInTheDocument();
    const confirm = within(dialog).getByRole("button", { name: "Approve proposal" });
    expect(confirm).toBeDisabled();
    await userEvent.click(within(dialog).getByLabelText(/I reviewed exactly what will change/));
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/approval"))).toBe(true));
    expect(calls.find((c) => c.path.endsWith("/approval"))?.body).toMatchObject({ decision: "approved", proposal_sha256: proposal.proposal_sha256 });
  });
});

describe("Delivery", () => {
  it("reviews and approves the exact change set; fake providers are labelled", async () => {
    const dc = fixture<{ id: string; changeset_sha256: string }>("delivery_case_awaiting");
    const cs = fixture<{ changeset_sha256: string }>("delivery_changeset_awaiting");
    navigation.params = { projectId: P, caseId: dc.id };
    const { calls } = mockApi({
      ...baseRoutes(),
      [`GET ${v1}/delivery/cases/${dc.id}`]: dc,
      [`GET ${v1}/delivery/cases/${dc.id}/changeset`]: cs,
      [`GET ${v1}/delivery/cases/${dc.id}/events`]: fixture("delivery_case_events"),
      [`GET ${v1}/delivery/cases/${dc.id}/report`]: fixture("delivery_report"),
      [`POST ${v1}/delivery/cases/${dc.id}/approval`]: { approval: {} },
    });
    const { default: DeliveryCasePage } = await import("@/app/(app)/projects/[projectId]/delivery/[caseId]/page");
    renderPage(<DeliveryCasePage />);
    expect(await screen.findByText("hash recomputed and valid")).toBeInTheDocument();
    expect(screen.getAllByText("fake · not live").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Review and approve" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/deterministic test repository, not GitHub/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("checkbox"));
    await userEvent.click(within(dialog).getByRole("button", { name: "Approve change set" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ decision: "approved", changeset_sha256: cs.changeset_sha256 });
  });

  it("explains why a delivery is blocked", async () => {
    const dc = { ...fixture<{ id: string } & Record<string, unknown>>("delivery_case"), state: "REJECTED", failure_code: "QUALITY_GATE_NOT_PASSED", failure_message: "Delivery is not eligible", eligibility: { eligible: false, checks: [{ check: "quality_gate", ok: false, detail: "latest gate decision: FAIL" }], problems: [{ code: "QUALITY_GATE_NOT_PASSED", message: "The quality gate is FAIL; delivery is blocked." }] } };
    navigation.params = { projectId: P, caseId: String(dc.id) };
    mockApi({ ...baseRoutes(), [`GET ${v1}/delivery/cases/${String(dc.id)}`]: dc, [`GET ${v1}/delivery/cases/${String(dc.id)}/changeset`]: fixture("delivery_changeset"), [`GET ${v1}/delivery/cases/${String(dc.id)}/events`]: fixture("delivery_case_events"), [`GET ${v1}/delivery/cases/${String(dc.id)}/report`]: fixture("delivery_report") });
    const { default: DeliveryCasePage } = await import("@/app/(app)/projects/[projectId]/delivery/[caseId]/page");
    renderPage(<DeliveryCasePage />);
    expect(await screen.findByText("Why this delivery is blocked")).toBeInTheDocument();
    expect(screen.getByText(/The quality gate is FAIL; delivery is blocked\./)).toBeInTheDocument();
  });

  it("represents deployment capabilities honestly and labels fake deployments", async () => {
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/delivery/capabilities`]: fixture("delivery_capabilities"),
      [`GET ${v1}/delivery/environments`]: fixture("delivery_environments"),
      [`GET ${v1}/delivery/targets`]: fixture("delivery_targets"),
      [`GET ${v1}/delivery/deployments`]: fixture("delivery_deployments"),
      [`GET ${v1}/delivery/cases`]: fixture("delivery_cases"),
      [`GET ${v1}/delivery/releases`]: fixture("delivery_releases"),
    });
    const { default: DeploymentsPage } = await import("@/app/(app)/projects/[projectId]/deployments/page");
    renderPage(<DeploymentsPage />);
    expect(await screen.findByText("No live deployment provider is integrated")).toBeInTheDocument();
    expect(screen.getByText(/not real deployments and never reach a real environment/)).toBeInTheDocument();
    expect((await screen.findAllByText("fake · not live")).length).toBeGreaterThan(0);
  });
});

describe("Approval Center", () => {
  it("discloses unavailable systems instead of presenting an empty approval queue as complete", async () => {
    const projects = fixture<Record<string, unknown>[]>("platform_projects");
    mockApi({...baseRoutes(), [`GET platform/organizations/${orgId()}/projects`]: projects});
    const {default: ApprovalsPage} = await import("@/app/(app)/approvals/page");
    renderPage(<ApprovalsPage/>);
    expect(await screen.findByText(/could not be checked; their approvals may be missing/)).toBeInTheDocument();
    expect(screen.getByText("No approvals returned from available systems")).toBeInTheDocument();
    expect(screen.queryByText("Nothing is waiting for a decision")).toBeNull();
  });

  it("collects pending decisions from each system with their exact hashes", async () => {
    const projects = fixture<{ id: string }[]>("platform_projects");
    const pid = projects[0]?.id ?? "";
    const p = `v1/projects/${pid}`;
    const qAwaiting = fixture<Record<string, unknown>>("quality_run_awaiting");
    const dAwaiting = fixture<Record<string, unknown>>("delivery_case_awaiting");
    mockApi({
      ...baseRoutes(),
      [`GET platform/organizations/${orgId()}/projects`]: projects,
      [`GET ${p}/runs`]: { items: [], total: 0, limit: 20, offset: 0 },
      [`GET ${p}/quality/runs`]: { items: [qAwaiting], total: 1, limit: 20, offset: 0 },
      [`GET ${p}/sandbox/executions`]: { items: [fixture("sandbox_execution_awaiting")], total: 1, limit: 50, offset: 0 },
      [`GET ${p}/recovery/cases`]: { items: [fixture("recovery_case_awaiting")], total: 1, limit: 50, offset: 0 },
      [`GET ${p}/delivery/cases`]: { items: [dAwaiting], total: 1, limit: 50, offset: 0 },
      [`GET ${p}/delivery/releases`]: { items: [] },
      // Phase 11: the project-level agent approvals list (real shape: fixture agent_project_approvals + one pending item).
      [`GET ${p}/agent-approvals?status=pending`]: {
        items: [...fixture<{ items: unknown[] }>("agent_project_approvals").items, {
          id: "ap-1", execution_id: "ex-1", agent_id: "engineering_planner", tool: "plan.propose_changes",
          operation_sha256: "e".repeat(64), status: "pending", requested_at: "2026-12-01T10:00:00+00:00",
          expires_at: "2026-12-02T10:00:00+00:00", decided_by: null, decided_at: null, note: null,
        }],
      },
    });
    const { default: ApprovalsPage } = await import("@/app/(app)/approvals/page");
    renderPage(<ApprovalsPage />);
    for (const system of ["Quality plan", "Sandbox execution", "Recovery proposal", "Repository delivery", "Agent tool call"]) {
      expect(await screen.findByText(system, { selector: "span" })).toBeInTheDocument();
    }
    expect(screen.getByText("5 pending")).toBeInTheDocument();
    expect(screen.getByText("engineering_planner requests plan.propose_changes")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Review/ })).toHaveLength(5);
    expect(screen.queryByRole("button", { name: /^approve/i })).not.toBeInTheDocument();
  });
});

describe("BuildSphere Bench (Phase 12)", () => {
  it("shows a run's real results, provenance and the scripted-mode label", async () => {
    const run = fixture<{ id: string; label: string }>("bench_run");
    navigation.params = { projectId: P, runId: run.id };
    mockApi({
      ...baseRoutes(),
      [`GET ${v1}/bench/runs/${run.id}`]: run,
      [`GET ${v1}/bench/runs/${run.id}/results`]: fixture("bench_results"),
    });
    const { default: RunPage } = await import("@/app/(app)/projects/[projectId]/bench/[runId]/page");
    renderPage(<RunPage />);
    expect(await screen.findByText("Scripted mode")).toBeInTheDocument();
    expect(await screen.findByText("srs-completeness-fitslot")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "JSON report" })).toHaveAttribute("href", expect.stringContaining(`/bench/runs/${run.id}/report?format=json`));
    await userEvent.click(screen.getByRole("button", { name: "Not passed" }));
    await waitFor(() => expect(screen.queryByText("sandbox-policy")).not.toBeInTheDocument());
    expect(screen.getByText("brief-srs-fitslot")).toBeInTheDocument();
  });

  it("compares compatible runs and refuses incompatible ones", async () => {
    const cmp = fixture<{ baseline: { id: string }; candidate: { id: string } }>("bench_compare");
    navigation.search = new URLSearchParams({ baseline: cmp.baseline.id, candidate: cmp.candidate.id });
    mockApi({ ...baseRoutes(), [`GET ${v1}/bench/compare?baseline=${cmp.baseline.id}&candidate=${cmp.candidate.id}`]: cmp });
    const { default: ComparePage } = await import("@/app/(app)/projects/[projectId]/bench/compare/page");
    const view = renderPage(<ComparePage />);
    expect(await screen.findByText("identical result digest")).toBeInTheDocument();
    expect(screen.getByText("Regressions (0)")).toBeInTheDocument();
    view.unmount();
    const bad = fixture<{ baseline: { id: string }; candidate: { id: string } }>("bench_compare_incompatible");
    navigation.search = new URLSearchParams({ baseline: bad.baseline.id, candidate: bad.candidate.id });
    mockApi({ ...baseRoutes(), [`GET ${v1}/bench/compare?baseline=${bad.baseline.id}&candidate=${bad.candidate.id}`]: bad });
    renderPage(<ComparePage />);
    expect(await screen.findByText("These runs cannot be compared")).toBeInTheDocument();
    expect(screen.queryByText(/Regressions \(/)).not.toBeInTheDocument();
  });

  it("lists readiness checks with evidence and no overall percentage", async () => {
    mockApi({ ...baseRoutes(), "GET platform/readiness": fixture("readiness") });
    const { default: ReadinessPage } = await import("@/app/(app)/readiness/page");
    renderPage(<ReadinessPage />);
    expect(await screen.findByText("Not production ready: critical blockers remain.")).toBeInTheDocument();
    const authGate = screen.getByRole("link", { name: "Production authentication (OIDC)" });
    const target = document.getElementById(authGate.getAttribute("href")!.slice(1));
    expect(target).toHaveTextContent("Production authentication (OIDC)");
    expect(screen.getAllByText(/Evidence:/).length).toBeGreaterThan(10);
    expect(screen.queryByText(/% ready/i)).not.toBeInTheDocument();
  });
});
