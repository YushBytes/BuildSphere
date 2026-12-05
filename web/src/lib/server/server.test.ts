import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const jar = new Map<string, string>();
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => (jar.has(name) ? { name, value: jar.get(name) } : undefined),
    set: (name: string, value: string) => jar.set(name, value),
    delete: (name: string) => jar.delete(name),
  }),
}));

const USER = "295663f1-17ba-464b-aadf-d96ffe20dbdd";
const ENV_KEYS = ["NODE_ENV", "BUILDSPHERE_AUTH_MODE", "BUILDSPHERE_ALLOW_DEV_IDENTITY", "BUILDSPHERE_DEV_USER_ID", "BUILDSPHERE_API_URL", "BUILDSPHERE_API_KEY"];
const saved: Record<string, string | undefined> = {};

beforeEach(() => {
  for (const k of ENV_KEYS) saved[k] = process.env[k];
  jar.clear();
  vi.stubEnv("NODE_ENV", "development");
  vi.stubEnv("BUILDSPHERE_API_URL", "http://backend.test");
  vi.stubEnv("BUILDSPHERE_API_KEY", "server-side-key");
  vi.stubEnv("BUILDSPHERE_AUTH_MODE", "");
  vi.stubEnv("BUILDSPHERE_ALLOW_DEV_IDENTITY", "");
  vi.stubEnv("BUILDSPHERE_DEV_USER_ID", "");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("identity adapter", () => {
  it("uses the development identity outside production", async () => {
    const { resolveIdentity } = await import("./identity");
    expect(resolveIdentity(USER)).toMatchObject({ mode: "development", development: true, userId: USER, productionOverride: false });
    expect(resolveIdentity("not-a-uuid").userId).toBeNull();
  });

  it("never falls back to the development identity in a production build", async () => {
    vi.stubEnv("NODE_ENV", "production");
    const { resolveIdentity } = await import("./identity");
    expect(resolveIdentity(USER)).toMatchObject({ mode: "none", userId: null });
    vi.stubEnv("BUILDSPHERE_AUTH_MODE", "development");
    expect(resolveIdentity(USER)).toMatchObject({ mode: "none", userId: null });
    vi.stubEnv("BUILDSPHERE_ALLOW_DEV_IDENTITY", "true");
    expect(resolveIdentity(USER)).toMatchObject({ mode: "development", productionOverride: true, userId: USER });
  });

  it("supports an explicit none mode", async () => {
    vi.stubEnv("BUILDSPHERE_AUTH_MODE", "none");
    const { resolveIdentity } = await import("./identity");
    expect(resolveIdentity(USER)).toMatchObject({ mode: "none", userId: null, development: false });
  });
});

function req(path: string, init: RequestInit & { headers?: Record<string, string> } = {}) {
  // Minimal NextRequest stand-in: the handler uses method, headers, nextUrl.search, arrayBuffer and signal.
  const url = new URL(`http://web.test/api/bs/${path}`);
  return Object.assign(new Request(url, init), { nextUrl: url }) as unknown as import("next/server").NextRequest;
}

async function call(path: string, init: RequestInit & { headers?: Record<string, string> } = {}) {
  const route = await import("@/app/api/bs/[...path]/route");
  const handler = (route as unknown as Record<string, (r: unknown, c: unknown) => Promise<Response>>)[(init.method ?? "GET").toUpperCase()];
  if (!handler) throw new Error("no handler");
  return handler(req(path, init), { params: Promise.resolve({ path: path.split("?")[0]?.split("/") ?? [] }) });
}

describe("API proxy", () => {
  it("adds the server-held key and the identity, and forwards no browser cookies", async () => {
    jar.set("bs_dev_user", USER);
    const upstream = vi.fn(async () => Response.json({ ok: true }));
    vi.stubGlobal("fetch", upstream);
    const r = await call("v1/projects/p1/runs?status=running", { headers: { cookie: "bs_dev_user=x; other=y", accept: "application/json" } });
    expect(r.status).toBe(200);
    const [url, init] = upstream.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://backend.test/v1/projects/p1/runs?status=running");
    const h = new Headers(init.headers);
    expect(h.get("x-api-key")).toBe("server-side-key");
    expect(h.get("x-user-id")).toBe(USER);
    expect(h.get("cookie")).toBeNull();
    // Proxied content can never execute as a document (Phase 11).
    expect(r.headers.get("content-security-policy")).toBe("default-src 'none'; frame-ancestors 'none'; sandbox");
    expect(r.headers.get("x-content-type-options")).toBe("nosniff");
  });

  it("refuses unknown paths (no open proxy)", async () => {
    const upstream = vi.fn();
    vi.stubGlobal("fetch", upstream);
    jar.set("bs_dev_user", USER);
    for (const p of ["etc/passwd", "v1/../platform/x", "internal/admin"]) {
      const r = await call(p);
      expect(r.status).toBe(404);
    }
    expect(upstream).not.toHaveBeenCalled();
  });

  it("requires an identity except for creating the first user", async () => {
    const upstream = vi.fn(async () => Response.json({ id: USER }, { status: 201 }));
    vi.stubGlobal("fetch", upstream);
    const denied = await call("platform/users/me");
    expect(denied.status).toBe(401);
    expect(await denied.json()).toMatchObject({ code: "identity_required" });
    const created = await call("platform/users", { method: "POST", body: JSON.stringify({ email: "a@b.c", name: "A" }), headers: { "content-type": "application/json" } });
    expect(created.status).toBe(201);
    expect(new Headers((upstream.mock.calls[0] as unknown as [string, RequestInit])[1].headers).get("x-user-id")).toBeNull();
  });

  it("fails closed when the server is not configured and maps upstream outages", async () => {
    vi.stubEnv("BUILDSPHERE_API_KEY", "");
    jar.set("bs_dev_user", USER);
    const r = await call("platform/users/me");
    expect(r.status).toBe(503);
    expect(await r.json()).toMatchObject({ code: "frontend_not_configured" });
    vi.stubEnv("BUILDSPHERE_API_KEY", "server-side-key");
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("connect ECONNREFUSED"); }));
    const down = await call("platform/users/me");
    expect(down.status).toBe(502);
    expect(await down.json()).toMatchObject({ code: "upstream_unreachable" });
  });

  it("passes backend errors through unchanged (the backend is authoritative)", async () => {
    jar.set("bs_dev_user", USER);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "User needs the owner role." }, { status: 403 })));
    const r = await call("v1/projects/p1/delivery/cases/c1/approval", { method: "POST", body: "{}" });
    expect(r.status).toBe(403);
    expect(await r.json()).toEqual({ detail: "User needs the owner role." });
  });
});

describe("session route", () => {
  it("sets an httpOnly development identity and refuses it when unavailable", async () => {
    const session = await import("@/app/api/session/route");
    const bad = await session.POST(new Request("http://web.test/api/session", { method: "POST", body: JSON.stringify({ userId: "nope" }) }) as never);
    expect(bad.status).toBe(422);
    const ok = await session.POST(new Request("http://web.test/api/session", { method: "POST", body: JSON.stringify({ userId: USER }) }) as never);
    expect(await ok.json()).toMatchObject({ userId: USER, development: true });
    expect(jar.get("bs_dev_user")).toBe(USER);
    vi.stubEnv("NODE_ENV", "production");
    const refused = await session.POST(new Request("http://web.test/api/session", { method: "POST", body: JSON.stringify({ userId: USER }) }) as never);
    expect(refused.status).toBe(403);
  });
});
