"use client";

import { Landing } from "@/components/entry/landing";
import { useSession } from "@/components/providers";
import { Workspace } from "@/components/workspace/workspace";

export default function HomePage() {
  const {session}=useSession();
  return session?.userId?<Workspace/>:<Landing/>;
}
