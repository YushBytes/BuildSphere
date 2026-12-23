import { type NextRequest, NextResponse } from "next/server";
import { applicationUrl } from "@/lib/server/origin";
import { apiCall, authMode, SESSION_COOKIE, validSessionToken } from "@/lib/server/identity";

export async function proxy(request:NextRequest) {
  const {mode}=authMode();
  if(mode==="development") return NextResponse.next();
  if(mode==="oidc") {
    const token=validSessionToken(request.cookies.get(SESSION_COOKIE)?.value);
    if(token) {
      try {
        const result=await apiCall("platform/users/me",{headers:{Authorization:`Bearer ${token}`}});
        if(result?.ok) return NextResponse.next();
      } catch { /* A failed session check cannot grant entry. */ }
    }
  }
  return NextResponse.redirect(applicationUrl(request,"/sign-in"));
}
export const config={
  matcher:["/import","/operations/:path*","/projects/:path*","/settings/:path*","/overview/:path*","/activity/:path*","/approvals/:path*","/readiness/:path*"],
};
