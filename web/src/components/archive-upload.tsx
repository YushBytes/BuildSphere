"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Field } from "@/components/ui/form";
import { Button, Notice, StatusBadge } from "@/components/ui/primitives";
import { repository } from "@/lib/api/endpoints";
import { TERMINAL_RUN } from "@/lib/status";

export function ArchiveUpload({projectId}:{projectId:string}) {
  const client=useQueryClient();
  const [file,setFile]=useState<File|null>(null);
  const upload=useMutation({mutationFn:async () => {
    if(!file || !file.name.toLowerCase().endsWith(".zip")) throw new Error("Choose a ZIP repository archive.");
    return repository.importArchive(projectId,file);
  },onSuccess:() => client.invalidateQueries({queryKey:["imports",projectId]})});
  const progress=useQuery({queryKey:["import-run",projectId,upload.data?.id],enabled:Boolean(upload.data?.id),
    queryFn:({signal}) => repository.importRun(projectId,upload.data!.id,signal),
    refetchInterval:q => q.state.data && !TERMINAL_RUN.has(q.state.data.status) ? 2000 : false});
  const status=progress.data?.status ?? upload.data?.status;
  useEffect(() => {if(status === "completed") void client.invalidateQueries({queryKey:["analyses",projectId]});},[status,client,projectId]);
  return <div className="space-y-3">
    <form className="space-y-3" onSubmit={e => {e.preventDefault();if(file && !upload.isPending) upload.mutate();}}>
      <Field label="Repository ZIP" hint="The server validates archive safety and size limits before analysis. Files are attached to this project.">{props => <input {...props} type="file" accept=".zip,application/zip" disabled={upload.isPending} onChange={e => {setFile(e.target.files?.[0] ?? null);upload.reset();}} className="block min-h-11 w-full text-xs text-muted file:mr-3 file:min-h-11 file:rounded-md file:border file:border-border file:bg-surface-2 file:px-3 file:text-fg"/>}</Field>
      <Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? "Uploading repository…" : "Attach and analyse archive"}</Button>
    </form>
    {upload.error && <Notice tone="warning" title="Repository upload failed">{upload.error.message}</Notice>}
    {upload.data && <div className="space-y-2 text-sm" aria-live="polite">
      <p className="flex flex-wrap items-center gap-2">Repository import <StatusBadge status={status}/></p>
      {progress.isError && <Notice tone="warning">Progress could not be loaded. <Button size="sm" onClick={() => void progress.refetch()}>Retry progress</Button></Notice>}
      {(status === "failed" || status === "cancelled") && <p>Analysis did not complete. Inspect the recorded workflow for details before retrying.</p>}
      <div className="flex flex-wrap gap-3"><Link className="text-accent underline" href={`/projects/${projectId}/workflows/${upload.data.id}`}>Inspect import workflow</Link>
        {status === "completed" && <Link className="text-accent underline" href={`/projects/${projectId}/xray?${new URLSearchParams(progress.data?.analysis_id ? {analysis:progress.data.analysis_id} : {})}`}>Explore imported architecture</Link>}
      </div>
    </div>}
  </div>;
}
