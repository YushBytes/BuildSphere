"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";

import { usePreference } from "@/lib/storage";
import { useProjects } from "@/lib/hooks";

const LAST_PROJECT = "bs.project";

export function useProjectContext(): string | null {
  const params = useParams<{ projectId?: string }>();
  const [last, setLast] = usePreference(LAST_PROJECT);
  const projects = useProjects();
  const available = projects.data?.filter(project => !project.is_archived) ?? [];
  useEffect(() => {
    if (params.projectId && params.projectId !== last) setLast(params.projectId);
  }, [params.projectId, last, setLast]);
  return params.projectId ?? available.find(project => project.id === last)?.id ?? available[0]?.id ?? null;
}
