import { Suspense } from "react";
import { FocusedImport } from "@/components/focused/import";

export default function ImportPage(){
  return <Suspense fallback={<p role="status">Opening import…</p>}><FocusedImport/></Suspense>;
}
