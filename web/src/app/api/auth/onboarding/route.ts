import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";
import { sameOrigin } from "@/lib/server/origin";
import { apiCall, authMode, SESSION_COOKIE, validSessionToken } from "@/lib/server/identity";
export async function POST(request:NextRequest) {
  if(!sameOrigin(request)) return NextResponse.json({detail:"Request origin rejected."},{status:403});
  const token=validSessionToken((await cookies()).get(SESSION_COOKIE)?.value);
  if(authMode().mode!=="oidc"||!token) return NextResponse.json({detail:"Sign in to continue."},{status:401});
  const body=await request.json().catch(()=>null);
  const r=await apiCall("auth/onboarding",{method:"POST",headers:{Authorization:`Bearer ${token}`},body});
  if(!r) return NextResponse.json({detail:"Service unavailable."},{status:503});
  return NextResponse.json(await r.json(),{status:r.status});
}
