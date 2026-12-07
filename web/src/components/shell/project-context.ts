"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";

import { usePreference } from "@/lib/storage";

const LAST_PROJECT = "bs.project";

export function useProjectContext(): string | null {
  const params = useParams<{ projectId?: string }>();
  const [last, setLast] = usePreference(LAST_PROJECT);
  useEffect(() => {
    if (params.projectId && params.projectId !== last) setLast(params.projectId);
  }, [params.projectId, last, setLast]);
  return params.projectId ?? last;
}
