import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { sameOrigin } from "@/lib/server/origin";
import { apiCall, authCookie, authMode, DEV_USER_COOKIE, resolveIdentity, SESSION_COOKIE, validSessionToken, validUserId } from "@/lib/server/identity";

/**
 * The current identity status (never a secret). In development mode only, selecting or clearing the development
 * user. In oidc mode the session is checked with the API (the cookie alone proves nothing) and no identity can be
 * chosen here: it only comes from a verified sign-in (/api/auth/login).
 */

export const dynamic = "force-dynamic";

export async function GET() {
  const jar = await cookies();
  const status = resolveIdentity(jar.get(DEV_USER_COOKIE)?.value);
  if (status.mode !== "oidc") return NextResponse.json(status);
  const token = validSessionToken(jar.get(SESSION_COOKIE)?.value);
  if (!token) return NextResponse.json({ ...status, reason: "Not signed in." });
  try {
    const r = await apiCall("platform/users/me", { headers: { Authorization: `Bearer ${token}` } });
    if (r && r.ok) {
      const me = (await r.json()) as { id: string };
      return NextResponse.json({ ...status, userId: me.id, reason: null });
    }
    return NextResponse.json({ ...status, reason: "Your session has expired or was revoked. Sign in again." });
  } catch {
    return NextResponse.json({ ...status, reason: "The BuildSphere API could not be reached." });
  }
}

export async function POST(request: NextRequest) {
  const status = resolveIdentity(undefined);
  if (status.mode !== "development") {
    return NextResponse.json({ code: "identity_mode_unavailable", detail: "The development identity is not available." }, { status: 403 });
  }
  const body = (await request.json().catch(() => ({}))) as { userId?: string };
  const userId = validUserId(body.userId);
  if (!userId) {
    return NextResponse.json({ code: "invalid_user_id", detail: "A user id is a UUID." }, { status: 422 });
  }
  const jar = await cookies();
  jar.set(DEV_USER_COOKIE, userId, { ...authCookie(60 * 60 * 24 * 30), sameSite: "strict" });
  return NextResponse.json(resolveIdentity(userId));
}

export async function DELETE(request:Request) {
  if(authMode().mode==="oidc"&&!sameOrigin(request)) return NextResponse.json({detail:"Request origin rejected."},{status:403});
  const jar = await cookies();
  jar.delete(DEV_USER_COOKIE);
  if (authMode().mode === "oidc") jar.delete(SESSION_COOKIE);
  return NextResponse.json(resolveIdentity(undefined));
}
