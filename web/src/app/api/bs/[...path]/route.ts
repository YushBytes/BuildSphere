import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { sameOrigin } from "@/lib/server/origin";
import { authMode, resolveIdentity, upstreamIdentity } from "@/lib/server/identity";

/**
 * Server-side proxy to the BuildSphere API (Phase 10). The browser calls /api/bs/<path>; this handler adds the service
 * API key and the identity header, so neither the key nor the identity mechanism is exposed to client code.
 *
 * - Only API path prefixes are forwarded (no open proxy); query strings are passed through unchanged.
 * - Cookies and browser credentials are never forwarded to the backend.
 * - Responses (including text/event-stream) are streamed back; backend errors are passed through as-is, because
 *   the backend is authoritative for every permission and validation decision.
 */

export const dynamic = "force-dynamic";

const ALLOWED = /^(health|platform\/[A-Za-z0-9/_.-]+|v1\/[A-Za-z0-9/_.{}-]+)$/;
const FORWARD_REQUEST_HEADERS = ["content-type", "accept", "idempotency-key", "last-event-id"];
const FORWARD_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "cache-control",
  "x-report-sha256",
  "x-report-artifact-id",
  "x-artifact-sha256",
  "x-content-type-options",
  "x-speech-generation-ms",
  "x-speech-cache",
  "x-speech-preparation-ms",
  "x-audio-duration-ms",
  "x-speech-model",
  "x-speech-voice",
  "x-segment-id",
];
const TIMEOUT_MS = 30_000;

function problem(status: number, code: string, detail: string) {
  return NextResponse.json({ code, detail }, { status });
}

class BodyTooLarge extends Error {}

async function guideBody(request: NextRequest, maximum: number): Promise<ArrayBuffer> {
  const declared = Number(request.headers.get("content-length"));
  if (Number.isFinite(declared) && declared > maximum) throw new BodyTooLarge();
  const reader = request.body?.getReader();
  if (!reader) return new ArrayBuffer(0);
  const blocks: Uint8Array[] = [];
  let count = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      count += value.byteLength;
      if (count > maximum) { await reader.cancel(); throw new BodyTooLarge(); }
      blocks.push(value);
    }
  } finally { reader.releaseLock(); }
  const body = new Uint8Array(count);
  let offset = 0;
  for (const block of blocks) { body.set(block, offset); offset += block.byteLength; }
  return body.buffer;
}

async function forward(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const joined = path.join("/");
  if (!ALLOWED.test(joined) || joined.includes("..")) {
    return problem(404, "not_found", "Unknown API path.");
  }
  const base = process.env.BUILDSPHERE_API_URL;
  const key = process.env.BUILDSPHERE_API_KEY;
  if (!base || !key) {
    return problem(503, "frontend_not_configured", "The web server is not configured with the BuildSphere API URL and key.");
  }
  const jar = await cookies();
  const mode = authMode().mode;
  const identityHeaders = upstreamIdentity(jar);
  // Creating a user needs no identity only in development (it is how the development onboarding starts); with a
  // real sign-in provider, accounts come from verified logins and nobody can create one anonymously.
  const anonymousAllowed = joined === "health" || (mode === "development" && joined === "platform/users" && request.method === "POST");
  if (!identityHeaders && !anonymousAllowed) {
    const reason = mode === "oidc" ? "Sign in to continue." : resolveIdentity(undefined).reason;
    return problem(401, "identity_required", reason ?? "No identity is available.");
  }

  if (mode === "oidc" && identityHeaders && !["GET", "HEAD"].includes(request.method) && !sameOrigin(request)) {
    return problem(403, "origin_rejected", "Request origin rejected.");
  }
  const headers = new Headers({ "X-API-Key": key });
  for (const [name, value] of Object.entries(identityHeaders ?? {})) headers.set(name, value);
  for (const name of FORWARD_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const streaming = (request.headers.get("accept") ?? "").includes("text/event-stream");
  const guide = joined.includes("/copilot/guide/");
  const testing = joined.includes("/user-testing/") || joined.includes("/backend-testing/");
  const testingAI = (testing && (joined.endsWith("/plans") || joined.endsWith("/runs") || joined.endsWith("/interpret"))) || (joined.includes("/insights/") && (joined.endsWith("/interpret") || joined.endsWith("/story")));
  const previewAI = /\/preview\/runs\/[^/]+\/diagnose$/.test(joined);
  const controller = new AbortController();
  const timer = streaming ? null : setTimeout(() => controller.abort(), testingAI ? 180_000 : previewAI ? 110_000 : guide ? 60_000 : TIMEOUT_MS);
  request.signal.addEventListener("abort", () => controller.abort());
  const target = `${base.replace(/\/$/, "")}/${joined}${request.nextUrl.search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: ["GET", "HEAD"].includes(request.method) ? undefined : guide || testing
        ? await guideBody(request, joined.includes("/backend-testing/") ? 96_000 : testing ? 16_384 : joined.endsWith("/transcribe") ? 700_000 : 32_768)
        : await request.arrayBuffer(),
      signal: controller.signal,
      cache: "no-store",
      redirect: "manual",
    });
  } catch (error) {
    if (error instanceof BodyTooLarge) return problem(413, "payload_too_large", "The guide request exceeded its size budget.");
    const aborted = error instanceof Error && error.name === "AbortError";
    return problem(aborted ? 504 : 502, aborted ? "upstream_timeout" : "upstream_unreachable",
      aborted ? "The BuildSphere API did not respond in time." : "The BuildSphere API could not be reached.");
  } finally {
    if (timer) clearTimeout(timer);
  }
  const out = new Headers();
  for (const name of FORWARD_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  if (streaming) out.set("cache-control", "private, no-store, no-transform");
  // Proxied API content is data, never a document: even if a browser rendered it, nothing could run or load.
  out.set("content-security-policy", "default-src 'none'; frame-ancestors 'none'; sandbox");
  out.set("x-content-type-options", "nosniff");
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
