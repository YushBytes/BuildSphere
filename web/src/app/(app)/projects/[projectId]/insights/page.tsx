"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Check,
  Copy,
  GitBranch,
  Link2,
  Network,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { request } from "@/lib/api/client";
import styles from "./insights.module.css";

type Evidence = {
  id: string;
  feature: string;
  category: string;
  summary: string;
  version_id: string;
  link: string;
  outcome: boolean | null;
  proof: { artifact_id: string; sha256: string } | null;
  source: { path: string; sha256?: string } | null;
  resource: { method: string; path: string } | null;
  data: Record<string, unknown>;
};
type Inference = {
  story: string;
  impact: string;
  possible_cause: string;
  recommended_action: string;
  uncertainty: string;
  evidence_ids: string[];
  revalidation_goal: string;
  provider: string;
  model: string;
};
type Finding = {
  id: string;
  title: string;
  state: string;
  priority: string;
  priority_reason: string;
  observed_problem: string;
  expected_behavior: string;
  impact: string;
  possible_cause: string;
  confidence: string;
  uncertainty: string[];
  evidence_ids: string[];
  counter_evidence_ids: string[];
  affected_source: { path: string }[];
  inference: Inference | null;
  handoff: { tool: string; run_id: string } | null;
};
type Review = {
  id: string;
  project_id: string;
  version_id: string;
  objective: string;
  created_at: string;
  findings: Finding[];
  evidence: Evidence[];
  relationships: {
    source: string;
    target: string;
    kind: string;
    category: string;
  }[];
  coverage: Record<
    string,
    { status: string; records: number; limits: string[] }
  >;
  story: {
    narrative: string;
    uncertainty?: string;
    evidence_ids: string[];
    qualification: string;
  } | null;
  lineage: {
    previous_capture: string | null;
    previous_version: string | null;
    commit_sha: string | null;
    ref: string | null;
    qualification: string;
  };
  readiness: {
    state: string;
    missing_or_partial: string[];
    mandatory_release_gates: string[];
    certification: false;
  };
};
const features = ["source", "browser", "api", "runtime", "quality", "recovery"];

function EvidenceMap({
  review,
  finding,
  selected,
  onSelect,
}: {
  review: Review;
  finding?: Finding;
  selected: string;
  onSelect: (id: string) => void;
}) {
  const linked = finding
    ? review.evidence.filter((item) => finding.evidence_ids.includes(item.id))
    : review.evidence;
  const observations = linked.filter((item) => item.feature !== "source");
  const representatives = features
    .filter((feature) => feature !== "source")
    .flatMap((feature) => {
      const matches = observations.filter((item) => item.feature === feature);
      const preferred =
        matches.find((item) => item.outcome === false) ||
        matches.find((item) => item.proof) ||
        matches[0];
      return preferred ? [preferred] : [];
    });
  const nodes = [
    ...linked.filter((item) => item.feature === "source").slice(0, 3),
    ...[
      ...representatives,
      ...observations.filter((item) => !representatives.includes(item)),
    ].slice(0, 5),
  ];
  const source = nodes.filter((item) => item.feature === "source");
  const observed = nodes.filter((item) => item.feature !== "source");
  const positions = new Map(
    nodes.map((item) => [
      item.id,
      {
        x: item.feature === "source" ? 20 : 278,
        y:
          48 +
          (item.feature === "source" ? source : observed).indexOf(item) * 74,
      },
    ]),
  );
  return (
    <div
      className={styles.mapScroll}
      role="region"
      aria-label="Interactive evidence map"
      tabIndex={0}
    >
      <div className={styles.mapCanvas}>
        <span className={styles.mapLabel} style={{ left: 20 }}>
          Source context
        </span>
        <span className={styles.mapLabel} style={{ left: 278 }}>
          Retained observations
        </span>
        <span className={styles.mapLabel} style={{ left: 550 }}>
          Reviewed concern
        </span>
        <svg aria-hidden="true" viewBox="0 0 790 455" className={styles.edges}>
          {review.relationships
            .filter(
              (edge) =>
                positions.has(edge.source) && positions.has(edge.target),
            )
            .map((edge, index) => {
              const a = positions.get(edge.source)!;
              const b = positions.get(edge.target)!;
              return (
                <path
                  key={index}
                  d={`M ${a.x + 105} ${a.y + 26} C 250 ${a.y + 26}, 250 ${b.y + 26}, ${b.x + 105} ${b.y + 26}`}
                  className={
                    edge.source === selected || edge.target === selected
                      ? styles.lit
                      : ""
                  }
                />
              );
            })}
          {finding &&
            observed.map((item) => {
              const p = positions.get(item.id)!;
              return (
                <path
                  key={item.id}
                  d={`M ${p.x + 210} ${p.y + 26} C 522 ${p.y + 26}, 522 204, 550 204`}
                  className={styles.support}
                />
              );
            })}
        </svg>
        {nodes.map((item) => {
          const p = positions.get(item.id)!;
          return (
            <button
              key={item.id}
              className={styles.evidenceNode}
              style={{ left: p.x, top: p.y }}
              data-category={item.category}
              aria-pressed={selected === item.id}
              onClick={() => onSelect(item.id)}
              aria-label={`Inspect ${item.feature}: ${item.summary}`}
            >
              <small>
                {item.feature} ·{" "}
                {item.outcome === false ? "expectation failed" : item.category}
              </small>
              <strong>
                {item.resource
                  ? `${item.resource.method} ${item.resource.path}`
                  : item.summary}
              </strong>
            </button>
          );
        })}
        {finding ? (
          <div
            className={styles.concernNode}
            style={{ left: 550, top: 154 }}
            data-state={finding.state}
          >
            <small>
              {finding.state === "contradictory"
                ? "Mixed measured outcomes"
                : finding.state === "unverified"
                  ? "Unverified suggestion"
                  : "Evidence-backed concern"}
            </small>
            <strong>{finding.title}</strong>
            <span>{finding.priority} priority</span>
          </div>
        ) : (
          <div className={styles.concernNode} style={{ left: 550, top: 154 }}>
            <Network size={23} />
            <p>
              {nodes.length
                ? "Explore the retained evidence. No concern was derived from the inspected scope."
                : "Capture project evidence to establish context."}
            </p>
          </div>
        )}
        <p className={styles.mapNote}>
          Connections show validated associations and attached evidence, not
          internal traces or verified causation.{" "}
          {linked.length > nodes.length
            ? `${linked.length - nodes.length} additional records remain available in the evidence list.`
            : ""}
        </p>
      </div>
    </div>
  );
}

export default function ProjectInsights() {
  const { projectId } = useParams<{ projectId: string }>();
  const cache = useQueryClient();
  const initial = (key: string) =>
    typeof window === "undefined"
      ? ""
      : new URLSearchParams(window.location.search).get(key) || "";
  const [version, setVersion] = useState("");
  const [reviewId, setReview] = useState(() => initial("review"));
  const [findingId, setFinding] = useState(() => initial("finding"));
  const [evidenceId, setEvidence] = useState("");
  const [objective, setObjective] = useState("reliability");
  const [required, setRequired] = useState([
    "source",
    "browser",
    "api",
    "runtime",
  ]);
  const [logs, setLogs] = useState(true);
  const [filter, setFilter] = useState("all");
  const [inspector, setInspector] = useState("finding");
  const [prompt, setPrompt] = useState("");
  const [copied, setCopied] = useState(false);
  const base = `/v1/projects/${projectId}/insights`;
  const snapshots = useQuery({
    queryKey: ["insight-snapshots", projectId],
    queryFn: ({ signal }) =>
      request<{ items: { id: string; commit_sha?: string; ref?: string }[] }>(
        `/v1/projects/${projectId}/repository/snapshots`,
        { signal },
      ),
  });
  const selectedVersion = version || snapshots.data?.items[0]?.id || "";
  const reviews = useQuery({
    queryKey: ["insight-reviews", projectId],
    queryFn: ({ signal }) =>
      request<{
        items: {
          id: string;
          version_id: string;
          objective: string;
          created_at: string;
        }[];
      }>(`${base}/reviews`, { signal }),
  });
  const id =
    reviewId ||
    reviews.data?.items.find((row) => row.version_id === selectedVersion)?.id ||
    "";
  const detail = useQuery<Review>({
    queryKey: ["insight-review", projectId, id],
    enabled: !!id,
    queryFn: ({ signal }) =>
      request<Review>(`${base}/reviews/${id}`, { signal }),
  });
  const current = detail.data;
  const finding =
    current?.findings.find((item) => item.id === findingId) ||
    current?.findings[0];
  const evidence = current?.evidence.find((item) => item.id === evidenceId);
  const history = useQuery({
    queryKey: ["insight-history", projectId, finding?.id, id],
    enabled: !!finding,
    queryFn: ({ signal }) =>
      request<{
        items: {
          review_id: string;
          version_id: string;
          state: string;
          created_at: string;
        }[];
        qualification: string;
      }>(`${base}/findings/${finding!.id}/history`, { signal }),
  });
  const selectedEvidence = useQuery({
    queryKey: ["insight-proof", projectId, id, evidenceId],
    enabled: !!evidenceId && inspector === "evidence",
    queryFn: ({ signal }) =>
      request<Evidence>(`${base}/reviews/${id}/evidence/${evidenceId}`, {
        signal,
        retries: 0,
      }),
    retry: false,
  });
  const save = (row: Review) => {
    setReview(row.id);
    cache.setQueryData(["insight-review", projectId, row.id], row);
    void cache.invalidateQueries({ queryKey: ["insight-reviews", projectId] });
  };
  const capture = useMutation({
    mutationFn: () =>
      request<Review>(`${base}/reviews`, {
        method: "POST",
        body: {
          version_id: selectedVersion,
          objective,
          required,
          capture_runtime_logs: logs,
        },
        timeoutMs: 110_000,
      }),
    onSuccess: (row) => {
      save(row);
      setFinding("");
      setEvidence("");
      setInspector("finding");
      setPrompt("");
    },
  });
  const synthesize = useMutation({
    mutationFn: () =>
      request<Review>(
        `${base}/reviews/${id}/findings/${finding!.id}/interpret`,
        { method: "POST", timeoutMs: 110_000 },
      ),
    onSuccess: save,
  });
  const story = useMutation({
    mutationFn: () =>
      request<Review>(`${base}/reviews/${id}/story`, {
        method: "POST",
        timeoutMs: 110_000,
      }),
    onSuccess: save,
  });
  const improvement = useMutation({
    mutationFn: () =>
      request<{ prompt: string }>(
        `${base}/reviews/${id}/findings/${finding!.id}/improvement`,
      ),
    onSuccess: (data) => {
      setPrompt(data.prompt);
      setCopied(false);
      setInspector("prompt");
    },
  });
  const busy = capture.isPending || synthesize.isPending || story.isPending;
  const error =
    capture.error ||
    synthesize.error ||
    story.error ||
    improvement.error ||
    detail.error;
  const chooseEvidence = (eid: string) => {
    setEvidence(eid);
    setInspector("evidence");
  };

  return (
    <section className={styles.workspace} aria-labelledby="insights-title">
      <header className={styles.heading}>
        <div>
          <h1 id="insights-title">Insights</h1>
          <p>What matters. Why it matters. Where the evidence leads.</p>
        </div>
        <Link href={`/projects/${projectId}/repository`}>
          Project source <ArrowUpRight size={16} />
        </Link>
      </header>
      <form
        className={styles.context}
        onSubmit={(event) => {
          event.preventDefault();
          capture.mutate();
        }}
      >
        <label>
          Source version
          <select
            value={selectedVersion}
            onChange={(event) => {
              setVersion(event.target.value);
              setReview("");
            }}
            disabled={busy}
          >
            {snapshots.data?.items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.commit_sha?.slice(0, 8) || item.id.slice(0, 8)}
                {item.ref ? ` · ${item.ref}` : ""}
              </option>
            ))}
          </select>
        </label>
        <label>
          Review objective
          <select
            value={objective}
            onChange={(event) => setObjective(event.target.value)}
            disabled={busy}
          >
            {[
              "reliability",
              "security",
              "usability",
              "maintainability",
              "release",
            ].map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <button
          className={styles.primary}
          disabled={busy || !selectedVersion || required.length === 0}
        >
          {capture.isPending ? "Capturing evidence…" : "Build Insights"}
        </button>
        <details>
          <summary>Verification scope</summary>
          <fieldset>
            <legend>Required evidence</legend>
            {features.map((feature) => (
              <label key={feature} className={styles.check}>
                <input
                  type="checkbox"
                  checked={required.includes(feature)}
                  onChange={(event) =>
                    setRequired((value) =>
                      event.target.checked
                        ? [...value, feature]
                        : value.filter((item) => item !== feature),
                    )
                  }
                />
                {feature}
              </label>
            ))}
            <label className={styles.check}>
              <input
                type="checkbox"
                checked={logs}
                onChange={(event) => setLogs(event.target.checked)}
              />
              Capture current redacted runtime logs
            </label>
          </fieldset>
        </details>
        <label>
          Capture history
          <select
            value={id}
            onChange={(event) => {
              setReview(event.target.value);
              setEvidence("");
              setFinding("");
              setInspector("finding");
              setPrompt("");
            }}
          >
            <option value="">Choose a capture</option>
            {reviews.data?.items.map((row) => (
              <option key={row.id} value={row.id}>
                {row.version_id.slice(0, 8)} · {row.objective} ·{" "}
                {new Date(row.created_at).toLocaleTimeString()}
              </option>
            ))}
          </select>
        </label>
      </form>
      {error && (
        <p className={styles.alert} role="alert">
          {error.message} Retained observations remain available.
        </p>
      )}
      {current ? (
        <>
          <div className={styles.scope}>
            <GitBranch size={16} />
            <span>
              Viewing version {current.version_id.slice(0, 8)}
              {current.lineage.commit_sha
                ? ` · commit ${current.lineage.commit_sha.slice(0, 8)}`
                : " · archive identity"}
              . Objective: {current.objective}.
            </span>
            {selectedVersion !== current.version_id && (
              <strong>
                The selected source and this historical capture differ.
              </strong>
            )}
          </div>
          <div className={styles.layout}>
            <aside className={styles.queue} aria-label="Prioritized findings">
              <h2>Review queue</h2>
              <label>
                Filter concerns
                <select
                  value={filter}
                  onChange={(event) => setFilter(event.target.value)}
                >
                  <option value="all">All priorities</option>
                  <option value="blocker">Blocker</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="contradictory">Mixed outcomes</option>
                </select>
              </label>
              {current.findings
                .filter(
                  (item) =>
                    filter === "all" ||
                    item.priority === filter ||
                    item.state === filter,
                )
                .map((item) => (
                  <button
                    key={item.id}
                    aria-current={finding?.id === item.id ? "true" : undefined}
                    onClick={() => {
                      setFinding(item.id);
                      setInspector("finding");
                      setPrompt("");
                      setEvidence("");
                    }}
                  >
                    <small>
                      {item.priority} ·{" "}
                      {item.state === "contradictory"
                        ? "mixed outcomes"
                        : item.state === "unverified"
                          ? "unverified suggestion"
                          : "observed concern"}
                    </small>
                    <strong>{item.title}</strong>
                    <span>{item.evidence_ids.length} supporting records</span>
                  </button>
                ))}
              {!current.findings.length && (
                <p>
                  No concern was derived from the inspected evidence. Missing
                  coverage remains unverified.
                </p>
              )}
            </aside>
            <div className={styles.focus}>
              <div className={styles.mapHeading}>
                <h2>Evidence map</h2>
                <button
                  disabled={busy || !current.evidence.length}
                  onClick={() => story.mutate()}
                >
                  {story.isPending
                    ? "Writing cited story…"
                    : "Tell project story"}
                </button>
                <span>Associations, not assumed causes</span>
              </div>
              <EvidenceMap
                review={current}
                finding={finding}
                selected={evidenceId}
                onSelect={chooseEvidence}
              />
              <details className={styles.evidenceList}>
                <summary>
                  Accessible evidence list · {current.evidence.length} retained
                  records
                </summary>
                {current.evidence.map((item) => (
                  <button key={item.id} onClick={() => chooseEvidence(item.id)}>
                    {item.feature}: {item.summary}
                    <small>
                      {item.category} · {item.id.slice(-6)}
                    </small>
                  </button>
                ))}
              </details>
              <div
                className={styles.tabs}
                role="group"
                aria-label="Insights inspection"
              >
                <button
                  aria-pressed={inspector === "finding"}
                  onClick={() => setInspector("finding")}
                >
                  Finding
                </button>
                <button
                  aria-pressed={inspector === "evidence"}
                  onClick={() => setInspector("evidence")}
                  disabled={!evidenceId}
                >
                  Evidence
                </button>
                <button
                  aria-pressed={inspector === "readiness"}
                  onClick={() => setInspector("readiness")}
                >
                  Readiness
                </button>
                <button
                  aria-pressed={inspector === "history"}
                  onClick={() => setInspector("history")}
                >
                  Version context
                </button>
                {prompt && (
                  <button
                    aria-pressed={inspector === "prompt"}
                    onClick={() => setInspector("prompt")}
                  >
                    Improvement prompt
                  </button>
                )}
              </div>
              {current.story && (
                <section className={styles.story}>
                  <h3>Project story · {current.objective}</h3>
                  <p>{current.story.narrative}</p>
                  {current.story.uncertainty && <p>Uncertainty: {current.story.uncertainty}</p>}
                  <small>
                    AI-inferred, evidence-cited. {current.story.qualification}
                  </small>
                  <div className={styles.citations}>
                    {current.story.evidence_ids.map((eid) => (
                      <button key={eid} onClick={() => chooseEvidence(eid)}>
                        {eid.slice(-6)}
                      </button>
                    ))}
                  </div>
                </section>
              )}
              <div className={styles.inspector}>
                {inspector === "finding" &&
                  (finding ? (
                    <>
                      <div className={styles.findingHeading}>
                        <div>
                          <h2>{finding.title}</h2>
                          <p>
                            {finding.priority} priority.{" "}
                            {finding.priority_reason}
                          </p>
                        </div>
                        <button
                          disabled={busy}
                          onClick={() => synthesize.mutate()}
                        >
                          <Sparkles size={16} />
                          {synthesize.isPending
                            ? "Synthesizing evidence…"
                            : "Explain with local AI"}
                        </button>
                      </div>
                      <div className={styles.reasoning}>
                        <section>
                          <h3>Observed problem</h3>
                          <p>{finding.observed_problem}</p>
                          <h3>Expected behavior</h3>
                          <p>{finding.expected_behavior}</p>
                          <h3>Affected functionality and source</h3>
                          {finding.affected_source.length ? (
                            finding.affected_source.map((source, index) => (
                              <p key={index}>{source.path}</p>
                            ))
                          ) : (
                            <p>
                              No exact affected source location was established.
                            </p>
                          )}
                        </section>
                        <section>
                          <h3>Impact</h3>
                          <p>{finding.inference?.impact || finding.impact}</p>
                          <h3>Possible cause · unverified</h3>
                          <p>
                            {finding.inference?.possible_cause ||
                              finding.possible_cause}
                          </p>
                          <h3>Confidence and uncertainty</h3>
                          <p>{finding.confidence}</p>
                          {finding.uncertainty.map((text) => (
                            <p key={text}>{text}</p>
                          ))}
                          {finding.inference && (
                            <p>{finding.inference.uncertainty}</p>
                          )}
                        </section>
                      </div>
                      <h3>Recommended next action</h3>
                      <p>
                        {finding.inference?.recommended_action ||
                          "Inspect the retained evidence and establish the cause before proposing a change."}
                      </p>
                      <div className={styles.citations}>
                        {finding.evidence_ids.map((eid) => (
                          <button key={eid} onClick={() => chooseEvidence(eid)}>
                            <Link2 size={14} />
                            {
                              current.evidence.find((item) => item.id === eid)
                                ?.feature
                            }{" "}
                            {eid.slice(-6)}
                            {finding.counter_evidence_ids.includes(eid)
                              ? " · counter-evidence"
                              : ""}
                          </button>
                        ))}
                      </div>
                      <div className={styles.actions}>
                        <button
                          onClick={() => improvement.mutate()}
                          disabled={improvement.isPending}
                        >
                          Prepare coding-agent prompt
                        </button>
                        {(finding.handoff
                          ? [finding.handoff.tool]
                          : ["backend-testing", "user-testing"]
                        ).map((tool) => (
                          <Link
                            key={tool}
                            href={`/projects/${projectId}/${tool}?insight=${finding.id}&review=${id}`}
                          >
                            Generate revalidation in{" "}
                            {tool === "backend-testing"
                              ? "Backend Lab"
                              : "User Testing Lab"}
                            <ArrowUpRight size={15} />
                          </Link>
                        ))}
                      </div>
                      <small>
                        Revalidation uses the native tool’s actual AI generation
                        and mandatory fresh scope approval. No source is
                        modified here.
                      </small>
                    </>
                  ) : (
                    <p>
                      Inspect the available evidence or capture a project
                      version with completed tests. Absence of a finding does
                      not establish correctness.
                    </p>
                  ))}
                {inspector === "evidence" && (
                  <>
                    {selectedEvidence.error ? (
                      <p role="alert">
                        The original integrity proof could not be verified. This
                        record cannot support a fresh inference.
                      </p>
                    ) : (
                      evidence && (
                        <>
                          <h2>{evidence.summary}</h2>
                          <p>
                            {evidence.category} · version{" "}
                            {evidence.version_id.slice(0, 8)}
                          </p>
                          <pre>
                            {JSON.stringify(
                              selectedEvidence.data?.data || evidence.data,
                              null,
                              2,
                            )}
                          </pre>
                          <Link href={evidence.link}>
                            Open original {evidence.feature} evidence{" "}
                            <ArrowUpRight size={15} />
                          </Link>
                        </>
                      )
                    )}
                  </>
                )}
                {inspector === "readiness" && (
                  <>
                    <h2>Evidence-based readiness</h2>
                    <p>
                      {current.readiness.state}. This is not production
                      certification.
                    </p>
                    <div className={styles.coverage}>
                      {Object.entries(current.coverage).map(
                        ([feature, value]) => (
                          <section key={feature}>
                            <h3>{feature}</h3>
                            <p>
                              {value.status} · {value.records} records
                            </p>
                            {value.limits.map((text, index) => (
                              <small key={index}>{text}</small>
                            ))}
                          </section>
                        ),
                      )}
                    </div>
                    <h3>Unverified release requirements</h3>
                    <ul>
                      {current.readiness.mandatory_release_gates.map((text) => (
                        <li key={text}>{text}</li>
                      ))}
                    </ul>
                    <p>
                      Required evidence still missing or partial:{" "}
                      {current.readiness.missing_or_partial.join(", ") ||
                        "none within the captured scope"}
                      .
                    </p>
                  </>
                )}
                {inspector === "history" && (
                  <>
                    <h2>Version-aware context</h2>
                    <p>{current.lineage.qualification}</p>
                    {current.lineage.previous_version && (
                      <p>
                        Previous capture version:{" "}
                        {current.lineage.previous_version}. Changed source or
                        missing observations do not verify resolution.
                      </p>
                    )}
                    <h3>Persistent finding history</h3>
                    {history.data?.items.map((row) => (
                      <button
                        key={row.review_id}
                        onClick={() => {
                          setReview(row.review_id);
                          setInspector("finding");
                        }}
                      >
                        {row.version_id.slice(0, 8)} · {row.state} ·{" "}
                        {new Date(row.created_at).toLocaleString()}
                      </button>
                    ))}
                    <p>
                      Full evolution comparison and revalidation lifecycle
                      remain Phase 14 work.
                    </p>
                  </>
                )}
                {inspector === "prompt" && (
                  <>
                    <h2>External coding-agent improvement prompt</h2>
                    <p>
                      Review the pinned evidence and scope before using this in
                      your coding agent. Nothing has been executed.
                    </p>
                    <textarea
                      aria-label="Coding-agent improvement prompt"
                      readOnly
                      value={prompt}
                      rows={14}
                    />
                    <button
                      onClick={async () => {
                        try {
                          await navigator.clipboard.writeText(prompt);
                          setCopied(true);
                        } catch {
                          setCopied(false);
                        }
                      }}
                    >
                      {copied ? <Check size={15} /> : <Copy size={15} />}{" "}
                      {copied ? "Copied" : "Copy prompt"}
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        </>
      ) : (
        <div className={styles.empty}>
          <Network size={42} />
          <h2>Bring the project’s evidence into focus</h2>
          <p>
            Choose an immutable source version and an objective. Build Insights
            from actual source, test and runtime records already authorized in
            this workspace.
          </p>
          <p>Missing or unverifiable evidence stays visible as a limitation.</p>
        </div>
      )}
    </section>
  );
}
