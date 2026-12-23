import { act, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { baseRoutes, mockApi, navigation, renderPage, SESSION } from "@/test/utils";

vi.mock("next/navigation", async () => (await import("@/test/utils")).navigationMock());

beforeEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  navigation.params = {};
  navigation.pathname = "/";
  navigation.replace.mockReset();
});

describe("application shell", () => {
  it("allows the anonymous public root without exposing a protected shell", async () => {
    mockApi(baseRoutes(), { ...SESSION, userId: null });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>Public landing</p></AppShell>);
    expect(await screen.findByText("Public landing")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name:"Home" })).not.toBeInTheDocument();
    expect(navigation.replace).not.toHaveBeenCalled();
  });
  it("marks global navigation active only on its own pages", async () => {
    const { isGlobalActive } = await import("@/components/shell/app-shell");
    expect(isGlobalActive("/", "/")).toBe(true);
    expect(isGlobalActive("/", "/projects")).toBe(false);
    expect(isGlobalActive("/projects", "/projects/abc")).toBe(true);
    expect(isGlobalActive("/projects", "/projects/abc/delivery")).toBe(false);
    expect(isGlobalActive("/settings", "/settings")).toBe(true);
  });

  it("omits project tools when there is no project context and labels the development identity", async () => {
    mockApi(baseRoutes());
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    expect(await screen.findByText("content")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Project tools" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "My projects" })).toHaveAttribute("href", "/projects");
    expect(screen.getByRole("link", { name: "My projects" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText(/unverified development stub/)).toBeInTheDocument();
  });

  it("enables project sections inside a project", async () => {
    navigation.params = { projectId: "11111111-2222-4333-8444-555555555555" };
    navigation.pathname = "/projects/11111111-2222-4333-8444-555555555555/quality";
    mockApi({ ...baseRoutes(), "GET platform/projects/11111111-2222-4333-8444-555555555555": { id: "p", name: "Gym Booking", organization_id: "o" } });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    const link = await screen.findByRole("link", { name: /Quality/ });
    expect(link).toHaveAttribute("href", "/projects/11111111-2222-4333-8444-555555555555/quality");
    expect(link).toHaveAttribute("aria-current", "page");
  });

  it("sends people without an identity away from protected projects to onboarding", async () => {
    navigation.pathname = "/projects";
    mockApi(baseRoutes(), { ...SESSION, userId: null });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/onboarding"));
    expect(screen.queryByText("content")).not.toBeInTheDocument();
  });

  it("session consumers see a newly selected identity (the browser race itself is covered by the live e2e)", async () => {
    const chosen = "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d";
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/session")) {
        return Response.json({ ...SESSION, userId: init?.method === "POST" ? chosen : null });
      }
      return Response.json({ code: "not_mocked", detail: url }, { status: 404 });
    }));
    const { useSession } = await import("@/components/providers");
    let select: ((id: string) => Promise<void>) | null = null;
    function Probe() {
      const { session, selectUser } = useSession();
      select = selectUser;
      return <p>user: {session?.userId ?? "none"}</p>;
    }
    renderPage(<Probe />);
    expect(await screen.findByText("user: none")).toBeInTheDocument();
    await act(async () => { await select?.(chosen); });
    expect(await screen.findByText(`user: ${chosen}`)).toBeInTheDocument();
  });

  it("sends people to onboarding when the API rejects their identity", async () => {
    mockApi({ ...baseRoutes(), "GET platform/organizations": () => Response.json({ code: "invalid_identity", detail: "Unknown user" }, { status: 401 }) });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/onboarding?reason=identity"));
  });

  it("warns loudly when a production build uses the development identity", async () => {
    mockApi(baseRoutes(), { ...SESSION, productionOverride: true });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    expect(await screen.findByText(/Production build using the UNVERIFIED development identity/)).toBeInTheDocument();
  });
});
