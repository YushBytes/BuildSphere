import { applicationUrl } from "@/lib/server/origin";
import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { apiCall, authCookie, authMode, LOGIN_COOKIE, SESSION_COOKIE } from "@/lib/server/identity";

/**
 * Completes an OpenID Connect sign-in (Phase 12). The API verifies state, browser binding, PKCE, the ID token's
 * signature, issuer, audience, expiry and nonce, then issues an opaque session token. It is stored only in an
 * httpOnly cookie. Failures never reveal why to the browser beyond a generic message.
 */

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const fail = (reason: string) => NextResponse.redirect(applicationUrl(request,`/onboarding?reason=${reason}`));
  if (authMode().mode !== "oidc") return fail("login_unavailable");
  const jar = await cookies();
  const binding = jar.get(LOGIN_COOKIE)?.value;
  jar.delete({ name: LOGIN_COOKIE, path: "/api/auth" });
  const code = request.nextUrl.searchParams.get("code");
  const state = request.nextUrl.searchParams.get("state");
  if (request.nextUrl.searchParams.get("error") || !code || !state || !binding) return fail("login_failed");
  const r = await apiCall("auth/oidc/callback", { method: "POST", body: { code, state, binding } }).catch(() => null);
  if (!r || !r.ok) return fail(r && r.status === 403 ? "not_permitted" : "login_failed");
  const session = (await r.json()) as { session_token: string; expires_at: string; return_to: string };
  const seconds = (Date.parse(session.expires_at) - Date.now()) / 1000;
  jar.set(SESSION_COOKIE, session.session_token, authCookie(seconds));
  const target = session.return_to.startsWith("/") && !session.return_to.startsWith("//") && !session.return_to.includes("\\") && !/[\x00-\x1f]/.test(session.return_to) ? session.return_to : "/";
  return NextResponse.redirect(applicationUrl(request,target));
}
