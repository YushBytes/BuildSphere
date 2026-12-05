import { screen, waitFor } from "@testing-library/react";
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
  it("marks global navigation active only on its own pages", async () => {
    const { isGlobalActive } = await import("@/components/shell/app-shell");
    expect(isGlobalActive("/", "/")).toBe(true);
    expect(isGlobalActive("/", "/projects")).toBe(false);
    expect(isGlobalActive("/projects", "/projects/abc")).toBe(true);
    expect(isGlobalActive("/projects", "/projects/abc/delivery")).toBe(false);
    expect(isGlobalActive("/settings", "/settings")).toBe(true);
  });

  it("disables project sections until a project is selected and labels the development identity", async () => {
    mockApi(baseRoutes());
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    expect(await screen.findByText("content")).toBeInTheDocument();
    const quality = screen.getByText("Quality").closest("[aria-disabled]");
    expect(quality).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByRole("link", { name: /Dashboard/ })).toHaveAttribute("aria-current", "page");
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

  it("sends people without an identity to onboarding", async () => {
    mockApi(baseRoutes(), { ...SESSION, userId: null });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    await waitFor(() => expect(navigation.replace).toHaveBeenCalledWith("/onboarding"));
    expect(screen.queryByText("content")).not.toBeInTheDocument();
  });

  it("warns loudly when a production build uses the development identity", async () => {
    mockApi(baseRoutes(), { ...SESSION, productionOverride: true });
    const { AppShell } = await import("@/components/shell/app-shell");
    renderPage(<AppShell><p>content</p></AppShell>);
    expect(await screen.findByText(/Production build using the UNVERIFIED development identity/)).toBeInTheDocument();
  });
});
