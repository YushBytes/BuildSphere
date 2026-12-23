import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Reference, Topic, Level } from "@/lib/api/understanding";
import { sharedIntelligence as api, type Evidence, type Job } from "@/lib/api/shared-intelligence";
import styles from "./understand.module.css";

export type Scope = { project: string; version: string; analysis: string };

function inScope(value: Evidence, scope: Scope) {
  const entry = value as Evidence & { project_id?: string; version_id?: string; analysis_id?: string };
  return entry.project_id === scope.project && entry.version_id === scope.version && entry.analysis_id === scope.analysis;
}

function Lines({ data }: { data: Evidence }) {
  return <pre tabIndex={0} aria-label={data.path}>{data.lines.map((line, n) =>
    <span key={n}><b>{data.start_line + n}</b>{line.replace(/\r?\n$/, "")}{"\n"}</span>)}</pre>;
}

function Source({ scope: { project, version, analysis }, item }: { scope: Scope; item: Reference }) {
  const query = useQuery({
    queryKey: ["guide-lines", project, version, analysis, item.symbol_id, item.line],
    queryFn: ({ signal }) => api.evidence(project, version, analysis, item.symbol_id, signal, item.line ?? undefined),
    retry: false,
  });
  if (query.isPending) return <p role="status">Opening source…</p>;
  if (!query.data || query.isError || !inScope(query.data, {project,version,analysis}) || query.data.symbol_id !== item.symbol_id || query.data.path !== item.path)
    return <p role="alert">This excerpt is unavailable for this version.</p>;
  return <Lines data={query.data} />;
}

export function Sources({ scope, items }: { scope: Scope; items: Reference[] }) {
  const [open, setOpen] = useState<number>();
  return <div className={styles.sources}>{items.map((item, n) =>
    <details key={item.symbol_id + n} open={open === n} onToggle={event => {
      if (event.currentTarget.open) setOpen(n);
      else setOpen(current => current === n ? undefined : current);
    }}>
      <summary>{item.path}{item.line ? ":" + item.line : ""}</summary>
      {open === n && <Source scope={scope} item={item} />}
    </details>)}</div>;
}

const active = (job?: Job) => job && ["pending", "running", "cancelling"].includes(job.status);

export function Explain({ scope: { project, version, analysis }, item, topic }: {
  scope: Scope; item: Reference; topic?: Topic;
}) {
  const client = useQueryClient();
  const [level, setLevel] = useState<Level>("beginner");
  const [question, setQuestion] = useState("");
  const [jobId, setJobId] = useState("");
  const available = useQuery({
    queryKey: ["guide-availability", project],
    queryFn: ({ signal }) => api.availability(project, signal), retry: false, staleTime: 30000,
  });
  const key = (id: string) => ["guide-answer", project, version, analysis, item.symbol_id, id];
  const query = useQuery({
    queryKey: key(jobId), enabled: !!jobId,
    queryFn: ({ signal }) => api.job(project, jobId, signal),
    refetchInterval: q => active(q.state.data) && !q.state.error ? 1400 : false,
  });
  const valid = (job: Job) => job.version_id === version && job.analysis_id === analysis;
  const submit = useMutation({
    mutationFn: () => {
      const purpose = topic?.category === "feature" ? "feature" : topic?.category === "technology" ? "technology" : "overview";
      const prompt = question.trim() || (topic?.category === "overview"
        ? "What does this project do, who might use it, and where should I begin? Cite source and distinguish stated intent from inferred behavior."
        : "Explain this part's role in the project, citing its source. Distinguish declarations from inferred behavior.");
      return api.submit(project, version, analysis, item.symbol_id, prompt,
        topic ? { topicId: topic.id, level, purpose, prompt } : undefined);
    },
    onSuccess: job => {
      if (!valid(job)) return;
      client.setQueryData(key(job.id), job);
      setJobId(job.id);
    },
  });
  const cancel = useMutation({
    mutationFn: () => api.cancel(project, jobId),
    onSuccess: value => {
      if (valid(value) && value.id === jobId) client.setQueryData(key(jobId), value);
    },
  });
  const job = query.data;
  const mismatch = (submit.data && !valid(submit.data)) || (job && (!valid(job) || job.id !== jobId));
  const result = !mismatch && !query.isError && job?.status === "completed" ? job.result : null;
  const running = active(job);
  const busy = submit.isPending || !!running;
  return <div className={styles.explain}>
    {available.isPending ? <p role="status">Checking local AI…</p>
      : !available.data?.available ? <p>Local AI unavailable. <button onClick={() => void available.refetch()}>Check again</button></p>
      : <form className={styles.bar} onSubmit={event => {
          event.preventDefault();
          if (busy) return;
          setJobId(""); cancel.reset(); submit.mutate();
        }}>
          <input aria-label="Question about the selected source" maxLength={500}
            placeholder="Ask about this source" value={question} disabled={busy}
            onChange={event => { setQuestion(event.target.value); setJobId(""); submit.reset(); cancel.reset(); }}/>
        {topic && <select aria-label="Explanation depth" disabled={busy} value={level} onChange={e => {
          setLevel(e.target.value as Level); setJobId(""); submit.reset();
        }}>
          <option value="beginner">Beginner</option><option value="developer">Developer</option><option value="advanced">Advanced</option>
        </select>}
        <button className="fc-secondary" type="submit" disabled={busy}>Explain with local AI</button>
      </form>}
    {busy && <div role="status">{job?.status === "cancelling" ? "Cancelling…" : "Preparing explanation…"}
      {running && <button disabled={cancel.isPending || job?.status === "cancelling"} onClick={() => cancel.mutate()}>Cancel</button>}</div>}
    {query.isError && <button onClick={() => void query.refetch()}>Retry status check</button>}
    {job?.status === "cancelled" && <p role="status">Explanation cancelled.</p>}
    {(mismatch || cancel.isError || submit.isError || job?.status === "failed") &&
      <p role="alert">{cancel.isError ? "Could not cancel. Try again." : "Could not verify a local explanation for this source."}</p>}
    {result && <section aria-label="Grounded explanation">
      <small>{result.model ?? "Static extraction"}{job?.cached ? " · cached" : ""}</small>
      {result.claims.map(claim => {
        const refs = claim.evidence_ids.map(id => result.evidence.find(e => e.id === id));
        if (!refs.length || refs.some(ref => !ref || !inScope(ref, {project,version,analysis}))) return <p key={claim.id}>Claim withheld because its sources are missing.</p>;
        return <div key={claim.id}>
          <strong>{claim.category === "source_confirmed" ? "Source fact" : "AI inference"}</strong>
          <p>{claim.text}</p>
          {refs.map(ref => ref && <details key={ref.id}><summary>{ref.path}:{ref.start_line}–{ref.end_line}</summary><Lines data={ref}/></details>)}
        </div>;
      })}
      {result.uncertainty && <p>{result.uncertainty}</p>}
    </section>}
  </div>;
}
