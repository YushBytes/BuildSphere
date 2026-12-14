import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";

import { ApiError, itemsOf, parseErrorBody, query, request } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function stubFetch(...responses: (Response | Error)[]) {
  const fn = vi.fn(async () => {
    const next = responses.shift();
    if (!next) throw new Error("no more responses");
    if (next instanceof Error) throw next;
    return next;
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("parseErrorBody", () => {
  it("reads the {code, detail} shape", () => {
    const e = parseErrorBody(409, { code: "changeset_mismatch", detail: "The hash does not match.", extra_field: 1 });
    expect(e).toMatchObject({ status: 409, code: "changeset_mismatch", detail: "The hash does not match.", kind: "conflict" });
    expect(e.extra).toEqual({ extra_field: 1 });
  });

  it("reads the FastAPI {detail} string shape and maps the kind", () => {
    expect(parseErrorBody(403, { detail: "User x needs the owner role." })).toMatchObject({ code: "forbidden", kind: "forbidden" });
    expect(parseErrorBody(404, { detail: "Project not found." }).kind).toBe("not_found");
  });

  it("turns validation lists into field errors without echoing input values", () => {
    const e = parseErrorBody(422, { detail: [{ type: "missing", loc: ["body", "name"], msg: "Field required", input: { secret: "x" } }] });
    expect(e.code).toBe("validation_error");
    expect(e.fieldErrors).toEqual([{ field: "name", message: "Field required" }]);
    expect(e.detail).toBe("name: Field required");
    expect(JSON.stringify(e)).not.toContain("secret");
  });

  it("falls back for unreadable bodies", () => {
    expect(parseErrorBody(503, null)).toMatchObject({ code: "unavailable", kind: "unavailable" });
    expect(parseErrorBody(500, "boom").kind).toBe("server");
  });
});

describe("request", () => {
  it("returns binary speech with measurement headers through the authenticated shared proxy", async () => {
    const response = new Response(new Uint8Array([82,73,70,70]), {headers:{"Content-Type":"audio/wav","X-Speech-Generation-Ms":"12"}});
    const fetchFn = stubFetch(response);
    const result = await request<Response>("v1/projects/p/copilot/guide/speech", {method:"POST",body:{run_id:"run"},accept:"response"});
    expect(result).toBe(response);
    expect(result.headers.get("X-Speech-Generation-Ms")).toBe("12");
    expect(fetchFn).toHaveBeenCalledTimes(1);
  });
  it("calls the proxy, never the backend directly, and sends JSON", async () => {
    const fetchFn = stubFetch(Response.json({ id: "p1" }, { status: 201 }));
    const data = await request<{ id: string }>("platform/organizations/o1/projects", { method: "POST", body: { name: "A" } });
    expect(data.id).toBe("p1");
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/bs/platform/organizations/o1/projects");
    expect(init.body).toBe(JSON.stringify({ name: "A" }));
    expect(new Headers(init.headers).get("X-API-Key")).toBeNull();
    expect(new Headers(init.headers).get("X-User-Id")).toBeNull();
  });

  it("throws ApiError with the backend's code", async () => {
    stubFetch(Response.json({ code: "not_awaiting_approval", detail: "Not waiting." }, { status: 409 }));
    await expect(request("x", { method: "POST" })).rejects.toMatchObject({ code: "not_awaiting_approval", status: 409 });
  });

  it("retries a GET once on a transient failure but never a POST", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const getFetch = stubFetch(new Response("", { status: 503 }), Response.json({ ok: true }));
    await expect(request("health")).resolves.toEqual({ ok: true });
    expect(getFetch).toHaveBeenCalledTimes(2);
    const postFetch = stubFetch(new Response("", { status: 503 }), Response.json({ ok: true }));
    await expect(request("x", { method: "POST", body: {} })).rejects.toBeInstanceOf(ApiError);
    expect(postFetch).toHaveBeenCalledTimes(1);
  });

  it("does not retry 4xx", async () => {
    const fetchFn = stubFetch(Response.json({ detail: "nope" }, { status: 403 }), Response.json({}));
    await expect(request("x")).rejects.toMatchObject({ status: 403 });
    expect(fetchFn).toHaveBeenCalledTimes(1);
  });

  it("reports network failures and cancellation distinctly", async () => {
    stubFetch(new TypeError("failed"), new TypeError("failed"));
    await expect(request("x", { retries: 0 })).rejects.toMatchObject({ status: 0, code: "network_error", kind: "network" });
    const controller = new AbortController();
    vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new Error("aborted"))))));
    const pending = request("x", { signal: controller.signal, retries: 0 });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ code: "cancelled" });
  });

  it("times out", async () => {
    vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => new Promise((_, reject) => init.signal?.addEventListener("abort", () => reject(new Error("aborted"))))));
    await expect(request("x", { timeoutMs: 10, retries: 0 })).rejects.toMatchObject({ code: "timeout", kind: "timeout" });
  });

  it("validates responses with a schema when given one", async () => {
    stubFetch(Response.json({ id: 5 }));
    await expect(request("x", { schema: z.object({ id: z.string() }) })).rejects.toMatchObject({ code: "invalid_response" });
    stubFetch(Response.json({ id: "a" }));
    await expect(request("x", { schema: z.object({ id: z.string() }) })).resolves.toEqual({ id: "a" });
  });

  it("returns text when asked", async () => {
    stubFetch(new Response("# SRS", { headers: { "content-type": "text/markdown" } }));
    await expect(request("x", { accept: "text" })).resolves.toBe("# SRS");
  });
});

describe("helpers", () => {
  it("builds query strings without empty values", () => {
    expect(query({ status: "running", limit: 20, empty: "", none: undefined, nil: null })).toBe("?status=running&limit=20");
    expect(query({})).toBe("");
  });

  it("reads items from pages and plain lists", () => {
    expect(itemsOf({ items: [1, 2], total: 2, limit: 50, offset: 0 })).toEqual([1, 2]);
    expect(itemsOf([3])).toEqual([3]);
    expect(itemsOf(undefined)).toEqual([]);
  });
});
