import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { sameOrigin } from "@/lib/server/origin";
import { apiCall, SESSION_COOKIE, validSessionToken } from "@/lib/server/identity";

/** Signs out (Phase 12): revokes the server-side session, clears the cookie, returns the provider's logout URL. */

export const dynamic = "force-dynamic";

export async function POST(request:Request) {
  if (!sameOrigin(request)) return NextResponse.json({detail:"Request origin rejected."},{status:403});
  const jar = await cookies();
  const token = validSessionToken(jar.get(SESSION_COOKIE)?.value);

  let endSessionUrl: string | null = null;
  if (token) {
    const r = await apiCall("auth/logout", { method: "POST", headers: { Authorization: `Bearer ${token}` } }).catch(() => null);
    if (!r || !r.ok) return NextResponse.json({detail:"Sign-out could not be confirmed. Please try again."},{status:503});
    if (r && r.ok) endSessionUrl = ((await r.json()) as { end_session_url: string | null }).end_session_url;
  }
  jar.delete(SESSION_COOKIE);
  return NextResponse.json({ signedOut: true, endSessionUrl });
}
