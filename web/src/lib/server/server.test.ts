import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const jar = new Map<string, string>();
const cookieOptions = new Map<string, Record<string, unknown>>();
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (name: string) => (jar.has(name) ? { name, value: jar.get(name) } : undefined),
    set: (name: string, value: string, options?: Record<string, unknown>) => {
      jar.set(name, value);
      cookieOptions.set(name, options ?? {});
    },
    delete: (name: string | { name: string }) => jar.delete(typeof name === "string" ? name : name.name),
  }),
}));

const USER = "295663f1-17ba-464b-aadf-d96ffe20dbdd";
const SESSION = "s".repeat(43);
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
  return Object.assign(new Request(url, { ...init, headers: { origin:"http://web.test", ...init.headers } }), { nextUrl: url }) as unknown as import("next/server").NextRequest;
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

describe("OIDC mode (Phase 12)", () => {
  beforeEach(() => {
    vi.stubEnv("BUILDSPHERE_AUTH_MODE", "oidc");
    cookieOptions.clear();
  });

  it("forwards the session as a bearer token and never a development identity", async () => {
    jar.set("bs_session", SESSION);
    jar.set("bs_dev_user", USER);
    const upstream = vi.fn(async () => Response.json({ ok: true }));
    vi.stubGlobal("fetch", upstream);
    expect((await call("v1/projects/p1/runs")).status).toBe(200);
    const h = new Headers((upstream.mock.calls[0] as unknown as [string, RequestInit])[1].headers);
    expect(h.get("authorization")).toBe(`Bearer ${SESSION}`);
    expect(h.get("x-user-id")).toBeNull();
  });

  it("requires a session and refuses anonymous account creation", async () => {
    const upstream = vi.fn(async () => Response.json({ ok: true }));
    vi.stubGlobal("fetch", upstream);
    expect((await call("v1/projects/p1/runs")).status).toBe(401);
    expect((await call("platform/users", { method: "POST", body: "{}" })).status).toBe(401);
    jar.set("bs_session", "not a token!");
    expect((await call("v1/projects/p1/runs")).status).toBe(401);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("starts a login with an httpOnly browser binding and redirects to the provider", async () => {
    const upstream = vi.fn(async (_url: string, init: RequestInit) => {
      expect(JSON.parse(String(init.body))).toMatchObject({ return_to: "/projects" });
      return Response.json({ authorization_url: "https://idp.example.com/authorize?state=x" });
    });
    vi.stubGlobal("fetch", upstream);
    const login = await import("@/app/api/auth/login/route");
    const url = new URL("http://web.test/api/auth/login?return_to=/projects");
    const r = await login.GET(Object.assign(new Request(url), { nextUrl: url }) as never);
    expect(r.status).toBe(307);
    expect(r.headers.get("location")).toBe("https://idp.example.com/authorize?state=x");
    expect(jar.get("bs_login")?.length).toBeGreaterThanOrEqual(40);
    expect(cookieOptions.get("bs_login")).toMatchObject({ httpOnly: true, sameSite: "lax", path: "/api/auth", maxAge: 600 });
    // Open redirects are refused before the API is even asked.
    const evil = new URL("http://web.test/api/auth/login?return_to=//evil.example");
    await login.GET(Object.assign(new Request(evil), { nextUrl: evil }) as never);
    expect(JSON.parse(String((upstream.mock.calls[1] as unknown as [string, RequestInit])[1].body)).return_to).toBe("/");
  });

  it("completes a login into an httpOnly, Secure-in-production session cookie", async () => {
    vi.stubEnv("NODE_ENV", "production");
    jar.set("bs_login", "b".repeat(43));
    const expires = new Date(Date.now() + 3600_000).toISOString();
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ session_token: SESSION, expires_at: expires, return_to: "/projects" })));
    const callback = await import("@/app/api/auth/callback/route");
    const url = new URL("http://web.test/api/auth/callback?code=c&state=s");
    const r = await callback.GET(Object.assign(new Request(url), { nextUrl: url }) as never);
    expect(r.headers.get("location")).toBe("http://web.test/projects");
    expect(jar.get("bs_session")).toBe(SESSION);
    expect(jar.has("bs_login")).toBe(false);
    expect(cookieOptions.get("bs_session")).toMatchObject({ httpOnly: true, secure: true, sameSite: "lax", path: "/" });
  });

  it("sends failed or replayed callbacks back to onboarding without a session", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ code: "login_rejected" }, { status: 401 })));
    const callback = await import("@/app/api/auth/callback/route");
    const noBinding = new URL("http://web.test/api/auth/callback?code=c&state=s");
    expect((await callback.GET(Object.assign(new Request(noBinding), { nextUrl: noBinding }) as never)).headers.get("location"))
      .toBe("http://web.test/onboarding?reason=login_failed");
    jar.set("bs_login", "b".repeat(43));
    const r = await callback.GET(Object.assign(new Request(noBinding), { nextUrl: noBinding }) as never);
    expect(r.headers.get("location")).toBe("http://web.test/onboarding?reason=login_failed");
    expect(jar.has("bs_session")).toBe(false);
  });

  it("signs out by revoking the server session and clearing the cookie", async () => {
    jar.set("bs_session", SESSION);
    const upstream = vi.fn(async () => Response.json({ revoked: true, end_session_url: "https://idp.example.com/logout" }));
    vi.stubGlobal("fetch", upstream);
    const logout = await import("@/app/api/auth/logout/route");
    const r = await logout.POST(new Request("http://web.test/api/auth/logout",{method:"POST",headers:{origin:"http://web.test"}}));
    expect(await r.json()).toEqual({ signedOut: true, endSessionUrl: "https://idp.example.com/logout" });
    expect(jar.has("bs_session")).toBe(false);
    expect(new Headers((upstream.mock.calls[0] as unknown as [string, RequestInit])[1].headers).get("authorization")).toBe(`Bearer ${SESSION}`);
  });

  it("verifies the session with the API before reporting a signed-in user", async () => {
    const session = await import("@/app/api/session/route");
    expect(await (await session.GET()).json()).toMatchObject({ mode: "oidc", userId: null, reason: "Not signed in." });
    jar.set("bs_session", SESSION);
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "expired" }, { status: 401 })));
    expect((await (await session.GET()).json()).userId).toBeNull();
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ id: USER })));
    expect((await (await session.GET()).json()).userId).toBe(USER);
    const choose = await session.POST(new Request("http://web.test/api/session", { method: "POST", body: JSON.stringify({ userId: USER }) }) as never);
    expect(choose.status).toBe(403); // no identity can be chosen in oidc mode
  });
});


describe("verified browser write origins",()=>{
  it("rejects a cross-origin write before contacting the API",async()=>{
    vi.stubEnv("BUILDSPHERE_AUTH_MODE","oidc");
    jar.set("bs_session",SESSION);
    const upstream=vi.fn();
    vi.stubGlobal("fetch",upstream);
    const response=await call("platform/organizations",{method:"POST",headers:{origin:"https://untrusted.example"},body:"{}"});
    expect(response.status).toBe(403);
    expect(upstream).not.toHaveBeenCalled();
  });
  it("keeps the session available to retry when backend revocation fails",async()=>{
    vi.stubEnv("BUILDSPHERE_AUTH_MODE","oidc");
    jar.set("bs_session",SESSION);
    vi.stubGlobal("fetch",vi.fn(async()=>Response.json({detail:"offline"},{status:503})));
    const logout=await import("@/app/api/auth/logout/route");
    const response=await logout.POST(new Request("http://web.test/api/auth/logout",{method:"POST",headers:{origin:"http://web.test"}}));
    expect(response.status).toBe(503);
    expect(jar.get("bs_session")).toBe(SESSION);
  });
});


describe("server protected route boundary",()=>{
  function routeRequest() {
    const url=new URL("http://web.test/projects/private");
    return Object.assign(new Request(url),{nextUrl:url,cookies:{get:(name:string)=>jar.has(name)?{value:jar.get(name)}:undefined}}) as never;
  }
  it("redirects anonymous and revoked sessions before rendering",async()=>{
    vi.stubEnv("BUILDSPHERE_AUTH_MODE","oidc");
    const {proxy}=await import("@/proxy");
    expect((await proxy(routeRequest())).headers.get("location")).toBe("http://web.test/sign-in");
    jar.set("bs_session",SESSION);
    vi.stubGlobal("fetch",vi.fn(async()=>Response.json({detail:"revoked"},{status:401})));
    expect((await proxy(routeRequest())).headers.get("location")).toBe("http://web.test/sign-in");
  });
  it("requires a successful backend check for a cookie session",async()=>{
    vi.stubEnv("BUILDSPHERE_AUTH_MODE","oidc");
    jar.set("bs_session",SESSION);
    const upstream=vi.fn(async()=>Response.json({id:USER}));
    vi.stubGlobal("fetch",upstream);
    const {proxy}=await import("@/proxy");
    expect((await proxy(routeRequest())).headers.get("x-middleware-next")).toBe("1");
    expect(new Headers((upstream.mock.calls[0] as unknown as [string,RequestInit])[1].headers).get("authorization")).toBe(`Bearer ${SESSION}`);
  });
});


describe("canonical public origin",()=>{
  it("keeps redirects and CSRF checks on the configured HTTPS origin behind a proxy",async()=>{
    vi.stubEnv("NODE_ENV","production");
    vi.stubEnv("BUILDSPHERE_PUBLIC_ORIGIN","https://app.example.com");
    const {applicationUrl,sameOrigin}=await import("./origin");
    const request=new Request("http://internal:3000/api/auth/callback",{headers:{origin:"https://app.example.com"}});
    expect(applicationUrl(request,"/onboarding").href).toBe("https://app.example.com/onboarding");
    expect(sameOrigin(request)).toBe(true);
    expect(sameOrigin(new Request(request.url,{headers:{origin:"https://untrusted.example"}}))).toBe(false);
  });
});


describe("cookie session mutation origin",()=>{
  it("refuses a cross-origin local-session clear",async()=>{
    vi.stubEnv("BUILDSPHERE_AUTH_MODE","oidc");
    jar.set("bs_session",SESSION);
    const route=await import("@/app/api/session/route");
    const response=await route.DELETE(new Request("http://web.test/api/session",{method:"DELETE",headers:{origin:"https://untrusted.example"}}));
    expect(response.status).toBe(403);
    expect(jar.get("bs_session")).toBe(SESSION);
  });
});
