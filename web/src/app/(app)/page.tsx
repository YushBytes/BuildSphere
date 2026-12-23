"use client";

import { Landing } from "@/components/entry/landing";
import { useSession } from "@/components/providers";
import { Library } from "@/components/focused/library";

export default function HomePage() {
  const {session}=useSession();
  return session?.userId?<Library/>:<Landing/>;
}
