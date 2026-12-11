/**
 * Test helpers (Phase 10). API responses come from src/test/fixtures/api, captured from the REAL backend by
 * tests/frontend_contract (BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1). No test calls a live backend or LLM.
 */
import { render, type RenderResult } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { Providers } from "@/components/providers";

const modules = import.meta.glob("./fixtures/api/*.json", { eager: true, import: "default" });

export function fixture<T = Record<string, unknown>>(name: string): T {
  const value = modules[`./fixtures/api/${name}.json`];
  if (value === undefined) throw new Error(`missing fixture ${name}`);
  return structuredClone(value) as T;
}

export interface Call {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

type Handler = unknown | ((call: Call) => Response | unknown);

export const USER_ID = "295663f1-17ba-464b-aadf-d96ffe20dbdd";

export const SESSION = { mode: "development", development: true, productionOverride: false, userId: USER_ID, apiConfigured: true, reason: null };

/**
 * Replaces fetch with a router keyed by "METHOD /path" (path relative to /api/bs/, query string ignored unless the key
 * contains "?"). Unmatched requests fail loudly with 404 so tests never silently depend on something unmocked.
 */
export function mockApi(routes: Record<string, Handler>, session: Record<string, unknown> | null = SESSION) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const headers = Object.fromEntries(new Headers(init?.headers).entries());
    let body: unknown = init?.body;
    if (typeof body === "string") {
      try {
        body = JSON.parse(body);
      } catch {
        // keep raw
      }
    }
    if (url.pathname === "/api/session") {
      return Response.json(session ?? { ...SESSION, userId: null });
    }
    const path = url.pathname.replace(/^\/api\/bs\//, "");
    calls.push({ method, path: path + url.search, body, headers });
    const key = [`${method} ${path}${url.search}`, `${method} ${path}`].find((k) => k in routes);
    if (!key) return Response.json({ code: "not_mocked", detail: `${method} ${path}` }, { status: 404 });
    const handler = routes[key];
    const result = typeof handler === "function" ? (handler as (c: Call) => unknown)({ method, path, body, headers }) : handler;
    if (result instanceof Response) return result;
    return Response.json(result);
  });
  vi.stubGlobal("fetch", fn);
  return { calls, fn };
}

/** Standard routes every page needs (identity and workspace). */
export function baseRoutes(): Record<string, Handler> {
  return {
    "GET platform/organizations": fixture("platform_organizations"),
    "GET platform/users/me": fixture("platform_me"),
    [`GET platform/organizations/${fixture<{organization:{id:string}}[]>("platform_organizations")[0]?.organization.id}/workspace`]: fixture("workspace_portfolio"),
  };
}

export function renderPage(ui: ReactElement): RenderResult {
  return render(<Providers>{ui}</Providers>);
}

export const navigation = {
  params: {} as Record<string, string>,
  search: new URLSearchParams(),
  pathname: "/",
  push: vi.fn(),
  replace: vi.fn(),
};

/** Call in a test file before importing pages: vi.mock("next/navigation", () => navigationMock()). */
export function navigationMock() {
  return {
    useParams: () => navigation.params,
    useSearchParams: () => navigation.search,
    usePathname: () => navigation.pathname,
    useRouter: () => ({ push: navigation.push, replace: navigation.replace, back: vi.fn(), refresh: vi.fn(), prefetch: vi.fn() }),
  };
}
