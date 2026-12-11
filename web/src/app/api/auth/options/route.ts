import { NextResponse } from "next/server";
import { apiCall, authMode } from "@/lib/server/identity";
export const dynamic="force-dynamic";
export async function GET() {
  if(authMode().mode!=="oidc") return NextResponse.json({configured:false,methods:[]});
  try {
    const r=await apiCall("auth/config");
    if(!r?.ok) return NextResponse.json({configured:false,methods:[]});
    const value=await r.json();
    return NextResponse.json({configured:value.mode==="oidc"&&value.oidc_configured,
      registration:Boolean(value.auto_provision),methods:Array.isArray(value.methods)?value.methods:[]});
  } catch { return NextResponse.json({configured:false,methods:[]}); }
}
