"use client";

import { useEffect } from "react";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useWorkspace } from "@/components/providers";
import { platform } from "@/lib/api/endpoints";

import { usePreference } from "@/lib/storage";
import { useProjects } from "@/lib/hooks";

const LAST_PROJECT = "bs.project";

export function useProjectContext(): string | null {
  const params = useParams<{ projectId?: string }>();
  const [last, setLast] = usePreference(LAST_PROJECT);
  const projects = useProjects();
  const {current} = useWorkspace();
  const available = projects.data?.filter(project => !project.is_archived) ?? [];
  const saved = useQuery({queryKey:["project",last],queryFn:({signal})=>platform.project(last!,signal),enabled:Boolean(last&&/^[0-9a-f-]{36}$/.test(last)&&current&&!params.projectId&&!available.some(project=>project.id===last))});
  useEffect(() => {
    if (params.projectId && params.projectId !== last) setLast(params.projectId);
  }, [params.projectId, last, setLast]);
  const savedId = saved.data?.organization_id===current?.organization.id&&!saved.data?.is_archived?saved.data?.id:null;
  return params.projectId ?? available.find(project => project.id === last)?.id ?? savedId ?? available[0]?.id ?? null;
}
