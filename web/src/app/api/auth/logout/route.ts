import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { apiCall, SESSION_COOKIE, validSessionToken } from "@/lib/server/identity";

/** Signs out (Phase 12): revokes the server-side session, clears the cookie, returns the provider's logout URL. */

export const dynamic = "force-dynamic";

export async function POST() {
  const jar = await cookies();
  const token = validSessionToken(jar.get(SESSION_COOKIE)?.value);
  jar.delete(SESSION_COOKIE);
  let endSessionUrl: string | null = null;
  if (token) {
    const r = await apiCall("auth/logout", { method: "POST", headers: { Authorization: `Bearer ${token}` } }).catch(() => null);
    if (r && r.ok) endSessionUrl = ((await r.json()) as { end_session_url: string | null }).end_session_url;
  }
  return NextResponse.json({ signedOut: true, endSessionUrl });
}
