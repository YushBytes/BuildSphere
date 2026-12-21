"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { SourceComparison } from "@/components/xray/source-comparison";
import { request } from "@/lib/api/client";
import styles from "./evolution.module.css";

type Revision = {
  import_id: string;
  version_id: string;
  manifest_sha256: string;
  commit_sha: string | null;
  ref: string | null;
  observed_at: string;
  ref_kind: string;
  new_content: boolean;
};
type FileChange = { path: string; change: "added" | "modified" | "removed" };
type Impact = {
  items: { importer: string; dependency: string; edge_id: string }[];
  truncated: boolean;
};
type Source = {
  items: FileChange[];
  total: number;
  direct_import_impact: Record<string, Impact | null>;
};
type Architecture = {
  items: {
    edge_id: string;
    kind: string;
    source_name: string;
    target_name: string;
    change: string;
    analysis_id: string;
    source_id: string;
  }[];
  total: number;
  functionality: {
    items: { node_id: string; kind: string; name: string; change: string }[];
    total: number;
  };
};
type Validation = {
  versions: {
    version_id: string;
    review_id: string | null;
    coverage: Record<string, string>;
    readiness: { state: string; mandatory_release_gates: string[] } | null;
  }[];
  findings: {
    id: string;
    title: string;
    state: string;
    baseline_evidence_ids: string[];
    candidate_evidence_ids: string[];
    native_tool: string | null;
    comparison_note: string;
  }[];
  qualification: string;
  mandatory_release_gates: string[];
};

export default function EvolutionPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const root = `/v1/projects/${projectId}`;
  const [pair, setPair] = useState({ before: "", after: "" });
  const [selection, setSelection] = useState("");
  const [tab, setTab] = useState("Source");
  const [offset, setOffset] = useState(0);
  const versions = useQuery({
    queryKey: ["evolution-history", projectId],
    queryFn: ({ signal }) =>
      request<{ items: Revision[]; has_more: boolean }>(
        `${root}/repository/version-history`,
        { signal },
      ),
  });
  const history = versions.data?.items ?? [];
  const revisions = Array.from(
    new Map(
      [...history].reverse().map((row) => [row.version_id, row]),
    ).values(),
  ).reverse();
  const after = pair.after || revisions[0]?.version_id || "";
  const before =
    pair.before ||
    revisions.find((row) => row.version_id !== after)?.version_id ||
    "";
  const ready = !!before && !!after && before !== after;
  const params = new URLSearchParams({ baseline: before, candidate: after });
  const files = useQuery({
    queryKey: ["evolution-files", projectId, before, after, offset],
    enabled: ready && tab === "Source",
    queryFn: ({ signal }) =>
      request<Source>(
        `${root}/repository/comparison?${params}&limit=50&offset=${offset}`,
        { signal },
      ),
  });
  const architecture = useQuery({
    queryKey: ["evolution-architecture", projectId, before, after, offset],
    enabled: ready && tab === "Architecture",
    queryFn: ({ signal }) =>
      request<Architecture>(
        `${root}/repository/relationship-comparison?${params}&limit=50&offset=${offset}`,
        { signal },
      ),
  });
  const validation = useQuery({
    queryKey: ["evolution-validation", projectId, before, after],
    enabled: ready && tab === "Validation",
    queryFn: ({ signal }) =>
      request<Validation>(
        `${root}/insights/evolution/validation-summary?${params}`,
        { signal },
      ),
  });
  const limitation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string | null }) =>
      request(
        `${root}/insights/evolution/versions/${after}/findings/${id}/limitation`,
        { method: "PUT", body: { reason } },
      ),
    onSuccess: () => validation.refetch(),
  });
  const revisionLabel = (row: Revision) =>
    (row.commit_sha || row.manifest_sha256).slice(0, 10);
  const file = files.data?.items.find((item) => item.path === selection);
  function compare(side: "before" | "after", id: string) {
    setPair({ before, after, [side]: id });
    setSelection("");
    setOffset(0);
  }
  function exportValidation() {
    if (!validation.data) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(validation.data, null, 2)], {
        type: "application/json",
      }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "buildsphere-validation.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const query =
    tab === "Source"
      ? files
      : tab === "Architecture"
        ? architecture
        : validation;
  const total =
    tab === "Source"
      ? files.data?.total
      : tab === "Architecture"
        ? architecture.data?.total
        : undefined;
  return (
    <section className={styles.workspace} aria-labelledby="evolution-heading">
      <header>
        <h1 id="evolution-heading">Project evolution</h1>
        <p>
          Follow immutable revisions from source changes to verification
          evidence.
        </p>
      </header>
      {versions.isPending && <p role="status">Loading version history…</p>}
      {versions.isError && <p role="alert">Version history is unavailable.</p>}
      <div className={styles.controls}>
        <Link href={`/projects/${projectId}/repository`}>
          Import a revision
        </Link>
        <button type="button" onClick={() => void versions.refetch()}>
          Check for new imports
        </button>
      </div>
      {ready && (
        <section aria-label="Compared revisions" className={styles.revisionPair}>
          {([
            ["Baseline", revisions.find(row => row.version_id === before), before],
            ["Candidate", revisions.find(row => row.version_id === after), after],
          ] as const).map(([label, revision, version]) => (
            <div key={label}>
              <h2>{label}</h2>
              <strong>{revision ? revisionLabel(revision) : version.slice(0, 12)}</strong>
              <p>{revision?.ref || "Immutable snapshot"}</p>
              <Link href={`/projects/${projectId}/code?version=${encodeURIComponent(version)}`} prefetch={false}>Inspect source</Link>
            </div>
          ))}
        </section>
      )}
      <nav aria-label="Version timeline" className={styles.timeline}>
        {history.map((row) => (
          <button
            key={row.import_id}
            type="button"
            onClick={() => compare("after", row.version_id)}
            aria-pressed={after === row.version_id}
          >
            <time dateTime={row.observed_at}>
              {new Date(row.observed_at).toLocaleDateString()}
            </time>
            <strong>{revisionLabel(row)}</strong>
            <span>
              {row.ref || "Archive snapshot"}
              {row.ref_kind === "tag" ? " · tag" : ""}
            </span>
            <small>{row.new_content ? "New source" : "Source reused"}</small>
          </button>
        ))}
      </nav>
      {versions.data?.has_more && (
        <p>Showing the latest 40 import observations.</p>
      )}
      <div className={styles.controls}>
        {(["before", "after"] as const).map((side) => (
          <label key={side}>
            {side === "before" ? "Baseline" : "Candidate"}
            <select
              aria-label={side === "before" ? "Baseline" : "Candidate"}
              value={side === "before" ? before : after}
              onChange={(event) => compare(side, event.target.value)}
            >
              <option value="">Choose a revision</option>
              {revisions.map((row) => (
                <option value={row.version_id} key={row.version_id}>
                  {revisionLabel(row)} · {row.ref || "archive"}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {ready && (
        <details className={styles.identity}>
          <summary>Exact revision identities</summary>
          {([before, after] as const).map((id, index) => {
            const revision = revisions.find((row) => row.version_id === id);
            return (
              revision && (
                <p key={id}>
                  {index === 0 ? "Baseline" : "Candidate"}{" "}
                  <code>{revision.commit_sha || revision.manifest_sha256}</code>{" "}
                  {revision.ref && `· ${revision.ref}`}
                </p>
              )
            );
          })}
        </details>
      )}
      {!ready && <p>Select two different immutable versions to compare.</p>}
      {ready && (
        <>
          <nav className={styles.tabs} aria-label="Comparison view">
            {["Source", "Architecture", "Validation"].map((value) => (
              <button
                key={value}
                aria-pressed={tab === value}
                onClick={() => {
                  setTab(value);
                  setOffset(0);
                }}
              >
                {value}
              </button>
            ))}
          </nav>
          {query.isPending && <p role="status">Loading comparison…</p>}
          {query.isError && <p role="alert">{query.error.message}</p>}
          <div key={`${before}/${after}/${tab}`} className={styles.changed}>
            {tab === "Source" && files.data && (
              <div className={styles.split}>
                <section>
                  <h2>Changed files</h2>
                  <ul>
                    {files.data.items.map((item) => (
                      <li key={item.path}>
                        <button
                          aria-pressed={selection === item.path}
                          onClick={() => setSelection(item.path)}
                        >
                          {item.path} <small>{item.change}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                  {!files.data.items.length && (
                    <p>No file changes on this page.</p>
                  )}
                </section>
                <section>
                  <h2>Direct import impact</h2>
                  {Object.entries(files.data.direct_import_impact).map(
                    ([side, impact]) => (
                      <div key={side}>
                        <h3>{side}</h3>
                        {impact ? (
                          <>
                            <ul>
                              {impact.items.map((item) => (
                                <li key={item.edge_id}>
                                  {item.importer} → {item.dependency}
                                </li>
                              ))}
                            </ul>
                            {!impact.items.length && (
                              <p>No direct imports found on this page.</p>
                            )}
                            {impact.truncated && (
                              <p>Showing the first 100 relationships.</p>
                            )}
                          </>
                        ) : (
                          <p>Analysis unavailable.</p>
                        )}
                      </div>
                    ),
                  )}
                </section>
                {file && (
                  <div className={styles.wide}>
                    <SourceComparison
                      key={`${before}/${after}/${file.path}`}
                      projectId={projectId}
                      baseline={before}
                      candidate={after}
                      path={file.path}
                      change={file.change}
                    />
                  </div>
                )}
              </div>
            )}
            {tab === "Architecture" && architecture.data && (
              <div className={styles.split}>
                <section>
                  <h2>Relationship changes</h2>
                  <ul>
                    {architecture.data.items.map((item) => (
                      <li key={`${item.change}/${item.edge_id}`}>
                        <Link
                          href={`/projects/${projectId}/xray?${new URLSearchParams({ analysis: item.analysis_id, node: item.source_id })}`}
                        >
                          {item.source_name} → {item.target_name}
                        </Link>{" "}
                        <small>
                          {item.change} {item.kind}
                        </small>
                      </li>
                    ))}
                  </ul>
                  {!architecture.data.items.length && (
                    <p>No extracted relationship changes.</p>
                  )}
                </section>
                <section>
                  <h2>Extracted functionality</h2>
                  <ul>
                    {architecture.data.functionality.items.map((item) => (
                      <li key={`${item.change}/${item.node_id}`}>
                        {item.name}{" "}
                        <small>
                          {item.change} {item.kind}
                        </small>
                      </li>
                    ))}
                  </ul>
                  {!architecture.data.functionality.items.length && (
                    <p>No added or removed endpoints, tables or components.</p>
                  )}
                  <p>
                    Runtime behavior is verified separately in the testing labs.
                  </p>
                </section>
              </div>
            )}
            {tab === "Validation" && validation.data && (
              <section>
                <h2>Validation evidence</h2>
                <p>{validation.data.qualification}</p>
                <button onClick={exportValidation}>
                  Export validation summary
                </button>
                <div className={styles.split}>
                  {validation.data.versions.map((version, i) => (
                    <section key={version.version_id}>
                      <h3>{i === 0 ? "Baseline" : "Candidate"}</h3>
                      {version.review_id ? (
                        <>
                          <Link
                            href={`/projects/${projectId}/insights?review=${version.review_id}`}
                          >
                            Open version evidence
                          </Link>
                          <p>{version.readiness?.state}</p>
                          <ul>
                            {Object.entries(version.coverage).map(
                              ([name, state]) => (
                                <li key={name}>
                                  {name}: {state}
                                </li>
                              ),
                            )}
                          </ul>
                        </>
                      ) : (
                        <p>No Insights capture for this version.</p>
                      )}
                    </section>
                  ))}
                </div>
                <h3>Finding history</h3>
                {limitation.isError && (
                  <p role="alert">{limitation.error.message}</p>
                )}
                <ul>
                  {validation.data.findings.map((item) => (
                    <li key={item.id}>
                      <strong>{item.title}</strong> · {item.state}
                      <p>{item.comparison_note}</p>
                      <small>
                        {" "}
                        {item.baseline_evidence_ids.length} baseline /{" "}
                        {item.candidate_evidence_ids.length} candidate records
                      </small>
                      {item.native_tool &&
                        validation.data?.versions[0]?.review_id &&
                        item.baseline_evidence_ids.length > 0 && (
                          <div>
                            <Link
                              href={`/projects/${projectId}/${item.native_tool}?${new URLSearchParams({ insight: item.id, review: validation.data.versions[0].review_id, version: after })}`}
                            >
                              Review revalidation scope for {item.title}
                            </Link>
                          </div>
                        )}
                      {item.state !== "verified resolved" && (
                        <details>
                          <summary>Record a limitation</summary>
                          <form
                            onSubmit={(event) => {
                              event.preventDefault();
                              const reason = String(
                                new FormData(event.currentTarget).get(
                                  "reason",
                                ) || "",
                              );
                              limitation.mutate({ id: item.id, reason });
                            }}
                          >
                            <label>
                              Reason{" "}
                              <input
                                name="reason"
                                required
                                minLength={12}
                                maxLength={400}
                              />
                            </label>
                            <button disabled={limitation.isPending}>
                              Accept for candidate
                            </button>
                            {item.state === "accepted limitation" && (
                              <button
                                type="button"
                                disabled={limitation.isPending}
                                onClick={() =>
                                  limitation.mutate({
                                    id: item.id,
                                    reason: null,
                                  })
                                }
                              >
                                Remove decision
                              </button>
                            )}
                          </form>
                        </details>
                      )}
                    </li>
                  ))}
                </ul>
                {validation.data.mandatory_release_gates.length > 0 && (
                  <>
                    <h3>Release requirements</h3>
                    <ul>
                      {validation.data.mandatory_release_gates.map((gate) => (
                        <li key={gate}>{gate}</li>
                      ))}
                    </ul>
                  </>
                )}
              </section>
            )}
          </div>
          {total !== undefined && total > 50 && (
            <div className={styles.controls}>
              <button
                disabled={!offset}
                onClick={() => {
                  setOffset(offset - 50);
                  setSelection("");
                }}
              >
                Previous page
              </button>
              <button
                disabled={offset + 50 >= total}
                onClick={() => {
                  setOffset(offset + 50);
                  setSelection("");
                }}
              >
                Next page
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
