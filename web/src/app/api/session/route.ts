import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { DEV_USER_COOKIE, resolveIdentity, validUserId } from "@/lib/server/identity";

/**
 * The current identity status (never a secret) and, in development mode only, selecting or clearing the development
 * user. The user id is kept in an httpOnly, SameSite=Strict cookie; nothing is written to browser storage.
 */

export const dynamic = "force-dynamic";

export async function GET() {
  const jar = await cookies();
  return NextResponse.json(resolveIdentity(jar.get(DEV_USER_COOKIE)?.value));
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
  jar.set(DEV_USER_COOKIE, userId, {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 24 * 30,
  });
  return NextResponse.json(resolveIdentity(userId));
}

export async function DELETE() {
  const jar = await cookies();
  jar.delete(DEV_USER_COOKIE);
  return NextResponse.json(resolveIdentity(undefined));
}
