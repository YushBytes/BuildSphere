"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, Circle, CircleAlert, LoaderCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { acquisition } from "@/lib/api/acquisition";
import { repository, runs } from "@/lib/api/endpoints";
import type { ImportRun } from "@/lib/api/types";
import { labelOf, TERMINAL_RUN } from "@/lib/status";

import { importError } from "./import-source";
import styles from "./import.module.css";

export interface ImportLocation {
  project: string;
  id: string;
}

const stages = {
  import: "Acquire and validate source",
  inventory: "Catalog project files",
  static: "Read supported source",
  dependencies: "Identify dependencies",
  api_db: "Find APIs and data models",
  architecture: "Identify components",
  risks: "Check source findings",
  graph: "Connect components",
  report: "Save the analysis",
};

function StageIcon({ state }: { state: string }) {
  if (state === "succeeded") return <Check size={17} aria-hidden />;
  if (state === "failed") return <CircleAlert size={17} aria-hidden />;
  if (state === "running") return <LoaderCircle size={17} aria-hidden className={styles.spin} />;
  return <Circle size={12} aria-hidden />;
}

export function ImportProgress({ location, initial, userId, onChangeSource }: {
  location: ImportLocation;
  initial?: ImportRun;
  userId: string;
  onChangeSource: () => void;
}) {
  const { project, id } = location;
  const client = useQueryClient();
  const heading = useRef<HTMLHeadingElement>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const queryKey = ["focused-import-run", userId, project, id] as const;
  const progress = useQuery({
    queryKey,
    queryFn: ({ signal }) => repository.importRun(project, id, signal),
    initialData: initial,
    retry: false,
    refetchInterval: (query) => !query.state.error && query.state.data && !TERMINAL_RUN.has(query.state.data.status) ? 1500 : false,
  });
  const run = progress.data;
  const status = run?.status;
  const complete = status === "completed" || status === "succeeded";
  const cancelled = status === "cancelled";
  const final = Boolean(status && TERMINAL_RUN.has(status));
  const stopping = Boolean(!final && (run?.cancel_requested_at || status === "cancel_requested"));
  const destination = complete && run?.snapshot_id && run.analysis_id
    ? `/projects/${encodeURIComponent(project)}/guide?${new URLSearchParams({ version: run.snapshot_id, analysis: run.analysis_id })}`
    : null;

  const action = useMutation({
    mutationFn: async (type: "cancel" | "resume") => {
      if (type === "cancel") return acquisition.cancel(project, id);
      return runs.resume(project, id);
    },
    onSuccess: async (result) => {
      setConfirmCancel(false);
      client.setQueryData<ImportRun>(queryKey, (old) => old ? { ...old, ...result } : undefined);
      await client.invalidateQueries({ queryKey });
    },
  });

  useEffect(() => {
    heading.current?.focus();
  }, []);
  useEffect(() => {
    if (!destination) return;
    for (const key of ["workspace-portfolio", "projects", "project-workspace", "analyses", "snapshots", "imports"]) {
      void client.invalidateQueries({ queryKey: [key] });
    }
  }, [destination, client]);

  const message = stopping ? "Stopping at the next checkpoint"
    : destination ? "Your project is ready"
    : complete ? "Source analysis is incomplete"
    : cancelled ? "Import cancelled"
    : status === "failed" ? "Import needs attention"
    : "Reading your source";

  return (
    <section className={styles.progress} aria-labelledby="import-progress-heading">
      <p className="fc-eyebrow">Source analysis</p>
      <h1 tabIndex={-1} ref={heading} id="import-progress-heading">{message}</h1>
      <p role="status" aria-live="polite" className="fc-muted">
        {destination ? "Start with what your project does, then trace the source behind it."
          : stopping ? "Some in-flight work may finish before the worker stops."
          : complete ? "The analysis finished without a complete source version. Try another import."
          : final ? labelOf(status) : run ? labelOf(status) : "Connecting to the import worker…"}
      </p>
      {progress.isError && <div className={styles.notice} role="alert">
        <p>{importError(progress.error, "Progress could not be refreshed. Your import may still be running.")}</p>
        <button type="button" className="fc-secondary" onClick={() => void progress.refetch()}>Refresh status</button>
      </div>}
      {run && <ul className={styles.stages} aria-label="Worker tasks">
        {Object.entries(stages).flatMap(([key, label]) => {
          const task = run.tasks.find((candidate) => candidate.key === key);
          if (!task) return [];
          return [<li key={key} data-state={task.status}>
            <span className={styles.stageIcon}><StageIcon state={task.status} /></span>
            <span>{label}</span>
            <small>{labelOf(task.status)}</small>
          </li>];
        })}
      </ul>}
      {status === "failed" && <p className={styles.notice} role="alert">
        {run?.tasks.find((task) => task.status === "failed")?.error_message || run?.error_message ||
          "The worker could not finish. Retry the saved import or choose a different source."}
      </p>}
      {action.isError && <p className={styles.notice} role="alert">{importError(action.error, "The request could not be confirmed. Refresh the import status and try again.")}</p>}
      {destination && <Link className="fc-primary" href={destination}>Open project guide <ArrowRight size={17} aria-hidden /></Link>}
      {run && !final && !stopping && !confirmCancel && <button type="button" disabled={action.isPending} className="fc-secondary" onClick={() => setConfirmCancel(true)}>Cancel import</button>}
      {run && !final && !stopping && confirmCancel && <div className={styles.notice}>
        <p>Stop this import? Any earlier source versions remain available.</p>
        <div className={styles.actions}>
          <button type="button" className="fc-secondary" disabled={action.isPending} onClick={() => { action.reset(); setConfirmCancel(false); }}>Keep importing</button>
          <button type="button" className="fc-secondary" disabled={action.isPending} onClick={() => action.mutate("cancel")}>Stop import</button>
        </div>
      </div>}
      {!destination && final && <div className={styles.actions}>
        {status === "failed" && <button type="button" className="fc-primary" disabled={action.isPending} onClick={() => action.mutate("resume")}>Retry saved import</button>}
        <button type="button" className="fc-secondary" disabled={action.isPending} onClick={onChangeSource}>Choose another source</button>
      </div>}
    </section>
  );
}
