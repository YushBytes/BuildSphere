import { applicationUrl } from "@/lib/server/origin";
import { randomBytes } from "node:crypto";

import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { apiCall, authCookie, authMode, LOGIN_COOKIE } from "@/lib/server/identity";

/**
 * Starts an OpenID Connect sign-in (Phase 12). A random browser binding is kept in a short-lived httpOnly cookie
 * (only this browser can complete the login: login CSRF protection); the API stores the login state, nonce and PKCE
 * verifier and returns the provider's authorization URL. Nothing about the login is exposed to page code.
 */

export const dynamic = "force-dynamic";

function safeReturnTo(value: string | null): string {
  return value && value.startsWith("/") && !value.startsWith("//") && !value.includes("\\") && value.length <= 200 ? value : "/";
}

export async function GET(request: NextRequest) {
  if (authMode().mode !== "oidc") return NextResponse.redirect(applicationUrl(request,"/onboarding"));
  const binding = randomBytes(32).toString("base64url");
  const r = await apiCall("auth/oidc/login", {
    method: "POST",
    body: { binding, return_to: safeReturnTo(request.nextUrl.searchParams.get("return_to")), provider: request.nextUrl.searchParams.get("provider") ?? undefined },
  }).catch(() => null);
  if (!r || !r.ok) return NextResponse.redirect(applicationUrl(request,"/onboarding?reason=login_unavailable"));
  const { authorization_url } = (await r.json()) as { authorization_url: string };
  if (!authorization_url.startsWith("https://") && process.env.NODE_ENV === "production") {
    return NextResponse.redirect(applicationUrl(request,"/onboarding?reason=login_unavailable"));
  }
  const jar = await cookies();
  jar.set(LOGIN_COOKIE, binding, authCookie(600, "/api/auth"));
  return NextResponse.redirect(authorization_url);
}
