"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import {
  BookOpen,
  Files,
  Focus,
  Search,
  GitBranch,
  ChevronRight,
  X,
  ArrowLeft,
  ArrowRight,
  Copy,
} from "lucide-react";
import { useSession } from "@/components/providers";
import { usePreference } from "@/lib/storage";
import { workspaceApi } from "@/lib/api/workspace";
import { repository } from "@/lib/api/endpoints";
import { itemsOf } from "@/lib/api/client";
import {
  codeRoot,
  codeQuery,
  type SourceRange,
  type Outline,
  type SearchResults,
  type CodeContext,
} from "@/lib/api/code";
import { sharedIntelligence } from "@/lib/api/shared-intelligence";
import { understandingApi } from "@/lib/api/understanding";
import { xrayRoot, xrayQuery, type Exploration } from "@/lib/api/xray";
import type { GraphNode } from "@/lib/api/types";
import { SourceInspector } from "@/components/understanding/experience";
import { Button, ButtonLink } from "@/components/ui/primitives";
import { QueryState, EmptyState } from "@/components/ui/states";
import styles from "@/components/code/workspace.module.css";
import { FeatureList, TreeDirectory } from "@/components/code/navigation";
const Editor = dynamic(() => import("@/components/xray/source-editor"), {
  ssr: false,
});
const Comparison = dynamic(() =>
  import("@/components/xray/snapshot-comparison").then(
    (m) => m.SnapshotComparison,
  ),
);

type Location = { path: string; line: number; end: number; symbol?: string };
const positive = (value: string | null) => {
  const line = Number(value);
  return Number.isSafeInteger(line) && line >= 1 ? Math.min(line, 1000000) : 1;
};
export default function CodeExplorer() {
  const { projectId } = useParams<{ projectId: string }>(),
    params = useSearchParams();
  const analyses = useQuery({
    queryKey: ["analyses", projectId],
    queryFn: ({ signal }) => repository.analyses(projectId, signal),
  });
  return (
    <QueryState query={analyses}>
      {(data) => {
        const ready = itemsOf(data).filter((a) => a.status === "ready"),
          requested = params.get("analysis");
        const selected = requested
          ? ready.find((a) => a.id === requested)
          : params.get("version")
            ? ready.find((a) => a.snapshot_id === params.get("version"))
            : ready[0];
        if (
          !selected ||
          (params.get("version") &&
            params.get("version") !== selected.snapshot_id)
        )
          return (
            <section className="py-12 text-center">
              <h1 className="text-lg font-medium">
                {requested
                  ? "This source analysis is unavailable"
                  : "Import a repository to explore its code"}
              </h1>
              <EmptyState
                title={
                  requested
                    ? "This source analysis is unavailable"
                    : "Import a repository to explore its code"
                }
                action={
                  <ButtonLink href={`/projects/${projectId}/repository`}>
                    Source versions
                  </ButtonLink>
                }
              />
            </section>
          );
        const changeVersion = (id: string) => {
          const url = new URL(window.location.href);
          url.searchParams.set("analysis", id);
          const target = ready.find((a) => a.id === id);
          if (target) url.searchParams.set("version", target.snapshot_id);
          url.searchParams.delete("node");
          url.searchParams.delete("relationship");
          url.searchParams.set("line", "1");
          url.searchParams.delete("end");
          window.history.pushState(null, "", url);
        };
        return (
          <div className={styles.explorer}>
            <header className={styles.masthead}>
              <div>
                <span className={styles.eyebrow}>
                  SOURCE INTELLIGENCE / READ ONLY
                </span>
                <h1>Read between the lines.</h1>
                <p>Follow the implementation. Keep the evidence in view.</p>
              </div>
              <label>
                Immutable source version
                <select
                  aria-label="Source version"
                  value={selected.id}
                  onChange={(e) => changeVersion(e.target.value)}
                >
                  {ready.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.snapshot_id.slice(0, 8)} · {a.analyzer_version}
                    </option>
                  ))}
                </select>
              </label>
            </header>
            <Workspace
              key={selected.id}
              project={projectId}
              version={selected.snapshot_id}
              analysis={selected.id}
              location={{
                path: params.get("file") ?? "",
                line: positive(params.get("line")),
                end: Math.max(
                  positive(params.get("line")),
                  positive(params.get("end") ?? params.get("line")),
                ),
                symbol: params.get("node") ?? undefined,
              }}
              topicId={params.get("topic") ?? ""}
              origin={params.get("origin") ?? ""}
              xrayMode={
                ["Product", "Journey", "Architecture"].includes(
                  params.get("xray_mode") ?? "",
                )
                  ? (params.get("xray_mode") ?? "")
                  : ""
              }
              relationship={params.get("relationship") ?? ""}
            />
          </div>
        );
      }}
    </QueryState>
  );
}

function Workspace({
  project,
  version,
  analysis,
  location,
  topicId,
  origin,
  xrayMode,
  relationship,
}: {
  project: string;
  version: string;
  analysis: string;
  location: Location;
  topicId: string;
  origin: string;
  xrayMode: string;
  relationship: string;
}) {
  useEffect(() => {
    void workspaceApi
      .visit(project, "code", version, new Date().toISOString())
      .catch(() => {});
  }, [project, version, analysis]);
  const root = codeRoot(project, version, analysis),
    path = location.path;
  const [tree, setTree] = useState(true),
    [intelligence, setIntelligence] = useState(true),
    [focus, setFocus] = useState(false),
    [panel, setPanel] = useState("outline");
  const [tabs, setTabs] = useState<string[]>(path ? [path] : []);
  const { session } = useSession();
  const [recentStored, setRecentStored] = usePreference(
    `bs.code.recent.${session?.userId}.${project}.${version}.${analysis}`,
  );
  const [savedLocation, setSavedLocation] = usePreference(
    `bs.code.resume.${session?.userId}.${project}.${version}.${analysis}`,
  );
  const [sequenceStored, setSequenceStored] = usePreference(
    `bs.code.sequence.${session?.userId}.${project}.${version}.${analysis}`,
  );
  const recent = parsePaths(recentStored);
  const sequence = parsePaths(sequenceStored);
  function setRecent(paths: string[]) {
    if (session?.userId) setRecentStored(JSON.stringify(paths.slice(0, 12)));
  }
  function updateSequence(paths: string[]) {
    if (session?.userId) setSequenceStored(JSON.stringify(paths.slice(0, 12)));
  }

  const selectionContext = `${path}:${location.line}:${location.end}`;
  const [rangeSelection, setRange] = useState({
      context: selectionContext,
      start: location.line,
      end: location.end,
    }),
    [selection, setSelection] = useState("");
  const range =
    rangeSelection.context === selectionContext
      ? rangeSelection
      : { start: location.line, end: location.end };
  const [wrap, setWrap] = useState(false),
    [font, setFont] = useState(15),
    [copied, setCopied] = useState("");
  const [query, setQuery] = useState(""),
    [submitted, setSubmitted] = useState(""),
    [mode, setMode] = useState("discovery"),
    [cursor, setCursor] = useState(0);
  const [fileOnly, setFileOnly] = useState(false);
  const [scope, setScope] = useState(""),
    [category, setCategory] = useState(""),
    [language, setLanguage] = useState(""),
    [sensitive, setSensitive] = useState(false);
  const [level, setLevel] = useState<CodeContext["level"]>("developer"),
    [kind, setKind] = useState<CodeContext["code_kind"]>("file");
  const [direction, setDirection] = useState("out"),
    [compare, setCompare] = useState(false);
  const activeTabs = [...new Set([...tabs, ...(path ? [path] : [])])].slice(-8);
  const start = Math.floor((location.line - 1) / 160) * 160 + 1;
  const source = useQuery({
    queryKey: ["code-source", project, version, analysis, path, start],
    queryFn: ({ signal }) =>
      codeQuery<SourceRange>(
        root,
        "source",
        { path, start, count: 160 },
        signal,
      ),
    enabled: !!path,
    retry: false,
    gcTime: 0,
  });
  const outline = useQuery({
    queryKey: ["code-outline", project, version, analysis, path],
    queryFn: ({ signal }) =>
      codeQuery<Outline>(root, "outline", { path, limit: 200 }, signal),
    enabled: !!path,
    retry: false,
    gcTime: 0,
  });
  const search = useQuery({
    queryKey: [
      "code-search",
      project,
      version,
      analysis,
      submitted,
      mode,
      scope,
      category,
      language,
      sensitive,
      cursor,
      fileOnly ? path : "",
    ],
    queryFn: ({ signal }) =>
      codeQuery<SearchResults>(
        root,
        "search",
        {
          query: submitted,
          file: fileOnly ? path : "",
          mode,
          prefix: scope,
          category,
          language,
          case_sensitive: sensitive,
          cursor,
          limit: 40,
        },
        signal,
      ),
    enabled: !!submitted,
    gcTime: 0,
  });
  const topics = useQuery({
    queryKey: ["understanding", project, version, analysis],
    queryFn: ({ signal }) =>
      understandingApi.context(project, version, analysis, signal),
  });
  const availability = useQuery({
    queryKey: ["local-ai", project],
    queryFn: ({ signal }) => sharedIntelligence.availability(project, signal),
    retry: false,
  });
  const symbols = outline.data?.items ?? [];
  const fileEntity = symbols.find((item) => item.kind === "file");
  useEffect(() => {
    if (
      location.symbol ||
      !fileEntity ||
      outline.data?.version_id !== version ||
      outline.data.analysis_id !== analysis
    )
      return;
    const url = new URL(window.location.href);
    if (url.searchParams.get("file") !== path) return;
    url.searchParams.set("node", fileEntity.id);
    window.history.replaceState(null, "", url);
  }, [location.symbol, fileEntity, outline.data, version, analysis, path]);
  const listedEntity = symbols.find((item) => item.id === location.symbol);
  const preciseEntity = useQuery({
    queryKey: [
      "code-entity",
      project,
      version,
      analysis,
      path,
      location.symbol,
    ],
    queryFn: ({ signal }) =>
      codeQuery<{ node: GraphNode }>(
        root,
        "entity",
        { path, node: location.symbol! },
        signal,
      ),
    enabled: !!location.symbol && outline.isSuccess && !listedEntity,
    retry: false,
    gcTime: 0,
  });
  const requestedSymbolUnavailable =
    !!location.symbol && !listedEntity && preciseEntity.isError;
  const entity = location.symbol
    ? (listedEntity ?? preciseEntity.data?.node)
    : (symbols.find((item) => item.kind === "file") ?? symbols[0]);
  const related = useQuery({
    queryKey: [
      "code-related",
      project,
      version,
      analysis,
      entity?.id,
      direction,
    ],
    queryFn: ({ signal }) =>
      xrayQuery<Exploration>(
        xrayRoot(project, version, analysis),
        "neighborhood",
        {
          node: entity!.id,
          direction,
          kinds:
            "CALLS,IMPORTS,DEPENDS_ON,REFERENCES,IMPLEMENTS,EXPOSES,READS_FROM,WRITES_TO,CONTAINS",
          depth: 1,
          max_nodes: 60,
        },
        signal,
      ),
    enabled: !!entity && panel === "relationships",
    gcTime: 0,
  });
  const findings = useQuery({
    queryKey: ["code-findings", project, analysis],
    queryFn: ({ signal }) => repository.findings(project, analysis, signal),
    enabled: !!path && panel === "relationships",
  });
  const pathFindings =
    findings.data?.items.filter((f) =>
      f.evidence.some((e) => e.path === path),
    ) ?? [];
  const features =
    topics.data?.topics.filter((t) =>
      ["feature", "workflow"].includes(t.category),
    ) ?? [];
  const topic =
    features.find((t) => t.id === topicId) ??
    features.find((t) => t.evidence.some((e) => e.path === path));
  function open(
    file: string,
    line = 1,
    end = line,
    symbol = "",
    featureTopic?: string,
  ) {
    setTabs([...new Set([...activeTabs, file])].slice(-8));
    setRecent([file, ...recent.filter((p) => p !== file)].slice(0, 12));
    if (session?.userId)
      setSavedLocation(JSON.stringify({ path: file, line, end }));

    setRange({ start: line, end, context: `${file}:${line}:${end}` });
    setSelection("");
    const url = new URL(window.location.href);
    url.searchParams.set("analysis", analysis);
    url.searchParams.set("version", version);
    url.searchParams.set("file", file);
    if (featureTopic) url.searchParams.set("topic", featureTopic);
    if (symbol) url.searchParams.set("node", symbol);
    else url.searchParams.delete("node");
    url.searchParams.set("line", String(line));
    url.searchParams.set("end", String(end));
    window.history.pushState(null, "", url);
  }
  async function copy(value: string, message: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(message);
    } catch {
      setCopied("Copy is unavailable in this browser.");
    }
  }
  function selectSymbol(symbol: GraphNode) {
    setKind(
      symbol.kind === "class"
        ? "class"
        : ["function", "endpoint"].includes(symbol.kind)
          ? "function"
          : ["file", "module"].includes(symbol.kind)
            ? "file"
            : "selection",
    );
    open(
      symbol.path ?? path,
      symbol.line_start ?? 1,
      symbol.line_end ?? symbol.line_start ?? 1,
      symbol.id,
    );
  }
  const explanationEntity = requestedSymbolUnavailable
    ? undefined
    : kind === "class"
      ? entity?.kind === "class"
        ? entity
        : symbols.find((n) => n.kind === "class")
      : kind === "function"
        ? ["function", "endpoint"].includes(entity?.kind ?? "")
          ? entity
          : symbols.find((n) => ["function", "endpoint"].includes(n.kind))
        : kind === "walkthrough" || kind === "interview"
          ? entity
          : (symbols.find((n) => n.kind === "file") ?? entity);
  const context: CodeContext = {
    code_kind: kind,
    level,
    ...(kind === "selection"
      ? { source_start: range.start, source_end: range.end }
      : {}),
  };
  const shownSource = source.data;
  return (
    <>
      <div className={styles.commandbar}>
        <div className={styles.tools}>
          <Button
            aria-label="Back through source navigation"
            onClick={() => window.history.back()}
          >
            <ArrowLeft size={16} />
          </Button>
          <Button
            aria-label="Forward through source navigation"
            onClick={() => window.history.forward()}
          >
            <ArrowRight size={16} />
          </Button>
          <Button
            aria-pressed={tree && !focus}
            onClick={() => {
              setFocus(false);
              setTree(!tree);
            }}
          >
            <Files size={16} />
            Files
          </Button>
          <Button
            aria-pressed={intelligence && !focus}
            onClick={() => {
              setFocus(false);
              setIntelligence(!intelligence);
            }}
          >
            <BookOpen size={16} />
            Intelligence
          </Button>
          <Button aria-pressed={focus} onClick={() => setFocus(!focus)}>
            <Focus size={16} />
            Focus reading
          </Button>
        </div>
        <nav aria-label="Related project tools">
          {origin === "learn" && (
            <Link
              href={`/projects/${project}/learn?${new URLSearchParams({ analysis, version, ...(topicId ? { topic: topicId } : {}) })}`}
            >
              Back to Learn My Project
            </Link>
          )}
          <Link
            href={`/projects/${project}/understand?${new URLSearchParams({ analysis, version, ...(topic ? { topic: topic.id } : {}) })}`}
          >
            Understand Source
          </Link>
          <Link
            href={`/projects/${project}/xray?${new URLSearchParams({ analysis, version, ...(entity ? { node: entity.id } : {}), ...(xrayMode ? { mode: xrayMode } : {}), ...(relationship ? { relationship } : {}) })}`}
          >
            <GitBranch size={14} />
            Project X-Ray
          </Link>
        </nav>
      </div>
      <form
        className={styles.searchbar}
        onSubmit={(e) => {
          e.preventDefault();
          setCursor(0);
          setSubmitted(mode === "literal" ? query : query.trim());
        }}
      >
        <Search size={18} aria-hidden />
        <label className="sr-only" htmlFor="source-search">
          Search source
        </label>
        <input
          id="source-search"
          placeholder="Find authentication, an API handler, a file or a symbol…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={160}
        />
        <select
          aria-label="Search mode"
          value={mode}
          onChange={(e) => {
            setMode(e.target.value);
            setCursor(0);
          }}
        >
          <option value="discovery">Relevant files</option>
          <option value="path">Filename / path</option>
          <option value="symbol">Symbols</option>
          <option value="literal">Literal source</option>
        </select>
        <Button type="submit" disabled={!query.trim()}>
          Search
        </Button>
        <details>
          <summary>Scope</summary>
          <div className={styles.searchFilters}>
            <label>
              <input
                type="checkbox"
                disabled={!path}
                checked={fileOnly}
                onChange={(e) => {
                  setFileOnly(e.target.checked);
                  setCursor(0);
                }}
              />
              Current file only
            </label>
            <label>
              Directory
              <input
                value={scope}
                onChange={(e) => {
                  setScope(e.target.value);
                  setCursor(0);
                }}
                placeholder="src/"
              />
            </label>
            <label>
              Category
              <select
                value={category}
                onChange={(e) => {
                  setCategory(e.target.value);
                  setCursor(0);
                }}
              >
                <option value="">All categories</option>
                {[
                  "source",
                  "test",
                  "documentation",
                  "configuration",
                  "dependencies",
                  "build",
                  "database",
                  "unknown",
                ].map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Language
              <input
                value={language}
                onChange={(e) => {
                  setLanguage(e.target.value);
                  setCursor(0);
                }}
                placeholder="python"
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={sensitive}
                onChange={(e) => {
                  setSensitive(e.target.checked);
                  setCursor(0);
                }}
              />
              Case sensitive
            </label>
          </div>
        </details>
      </form>
      {submitted && (
        <section className={styles.results} aria-label="Source search results">
          <header>
            <h2>Search · {submitted}</h2>
            <Button onClick={() => setSubmitted("")}>Close search</Button>
          </header>
          <QueryState query={search}>
            {(data) => (
              <>
                <p>
                  {data.total === null
                    ? `${data.items.length} matches on this page · ${data.scanned_files} files scanned`
                    : `${data.total} matches`}{" "}
                  · {data.semantics ?? "Stored parser metadata"}
                </p>
                <ul>
                  {data.items.map((r, i) => (
                    <li key={`${r.path}:${r.line}:${i}`}>
                      <button
                        onClick={() => {
                          open(r.path, r.line ?? 1, r.line ?? 1, r.id ?? "");
                          setSubmitted("");
                        }}
                      >
                        <span>
                          {r.path}:{r.line ?? "—"}
                        </span>
                        <code>{r.excerpt}</code>
                      </button>
                    </li>
                  ))}
                </ul>
                {!data.items.length && (
                  <p>No matches in this page’s search scope.</p>
                )}
                {data.next_cursor !== null && (
                  <Button onClick={() => setCursor(data.next_cursor!)}>
                    Next results / scan next batch
                  </Button>
                )}
              </>
            )}
          </QueryState>
        </section>
      )}
      {requestedSymbolUnavailable && (
        <p role="alert">
          The requested symbol is unavailable in this file/version. Choose a
          stored declaration to continue.
        </p>
      )}
      <div
        className={styles.workspace}
        data-tree={tree && !focus}
        data-inspector={intelligence && !focus}
      >
        {tree && !focus && (
          <aside className={styles.treePane} aria-label="Source navigation">
            <header>
              <h2>Source map</h2>
              <span>{version.slice(0, 8)}</span>
            </header>
            <details open={!path}>
              <summary>Explore by functionality</summary>
              <FeatureList topics={features} open={open} />
            </details>
            <div
              onKeyDown={(e) => {
                const buttons = Array.from(
                  e.currentTarget.querySelectorAll<HTMLElement>(
                    '[role="treeitem"]',
                  ),
                );
                const index = buttons.indexOf(
                  document.activeElement as HTMLElement,
                );
                if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  buttons[
                    Math.max(
                      0,
                      Math.min(
                        buttons.length - 1,
                        index + (e.key === "ArrowDown" ? 1 : -1),
                      ),
                    )
                  ]?.focus();
                }
                if (e.key === "Home") {
                  e.preventDefault();
                  buttons[0]?.focus();
                }
                if (e.key === "End") {
                  e.preventDefault();
                  buttons.at(-1)?.focus();
                }
              }}
            >
              <TreeDirectory
                key={path}
                root={root}
                prefix=""
                active={path}
                open={open}
                depth={0}
              />
            </div>
            <details>
              <summary>Your reading sequence</summary>
              <Button
                size="sm"
                disabled={
                  !path || sequence.includes(path) || sequence.length >= 12
                }
                onClick={() => updateSequence([...sequence, path])}
              >
                Save current file
              </Button>
              <ol>
                {sequence.map((file, index) => (
                  <li key={file}>
                    <button
                      className={styles.fileButton}
                      onClick={() => open(file)}
                    >
                      {index + 1}. {file}
                    </button>
                    <Button
                      size="sm"
                      aria-label={`Move ${file} earlier`}
                      disabled={!index}
                      onClick={() => {
                        const next = [...sequence];
                        [next[index - 1], next[index]] = [
                          next[index]!,
                          next[index - 1]!,
                        ];
                        updateSequence(next);
                      }}
                    >
                      Earlier
                    </Button>
                    <Button
                      size="sm"
                      aria-label={`Remove ${file} from reading sequence`}
                      onClick={() =>
                        updateSequence(sequence.filter((p) => p !== file))
                      }
                    >
                      Remove
                    </Button>
                  </li>
                ))}
              </ol>
              <p>
                Up to twelve source paths, saved only for your account and this
                immutable version.
              </p>
            </details>
            <details>
              <summary>Recently viewed</summary>
              {recent.map((p) => (
                <button
                  key={p}
                  className={styles.fileButton}
                  onClick={() => open(p)}
                >
                  {p}
                </button>
              ))}
            </details>
          </aside>
        )}
        <section
          className={styles.reading}
          aria-label="Source reading workspace"
        >
          <nav className={styles.tabs} aria-label="Open source files">
            {activeTabs.map((file) => (
              <div key={file} data-active={file === path}>
                <button onClick={() => open(file)}>
                  {file.split("/").at(-1)}
                </button>
                <button
                  aria-label={`Close ${file}`}
                  onClick={() => {
                    const left = activeTabs.filter((p) => p !== file);
                    setTabs(left);
                    if (file === path) {
                      if (left.length) open(left.at(-1)!);
                      else {
                        const url = new URL(window.location.href);
                        url.searchParams.delete("file");
                        window.history.pushState(null, "", url);
                      }
                    }
                  }}
                >
                  <X size={13} />
                </button>
              </div>
            ))}
          </nav>
          {path ? (
            <>
              <nav
                className={styles.breadcrumbs}
                aria-label="Source path breadcrumbs"
              >
                {path.split("/").map((part, index, all) => (
                  <span key={index}>
                    {index > 0 && <ChevronRight size={12} />}
                    <button
                      onClick={() => {
                        setScope(all.slice(0, index + 1).join("/"));
                        setTree(true);
                      }}
                    >
                      {part}
                    </button>
                  </span>
                ))}
              </nav>
              <div className={styles.sourceTools}>
                <label>
                  <input
                    type="checkbox"
                    checked={wrap}
                    onChange={(e) => setWrap(e.target.checked)}
                  />
                  Wrap lines
                </label>
                <label>
                  Text size
                  <select
                    value={font}
                    onChange={(e) => setFont(Number(e.target.value))}
                  >
                    {[14, 15, 16, 18].map((n) => (
                      <option key={n} value={n}>
                        {n}px
                      </option>
                    ))}
                  </select>
                </label>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = Number(new FormData(e.currentTarget).get("line"));
                    const end =
                      Number(new FormData(e.currentTarget).get("end")) || n;
                    if (
                      n >= 1 &&
                      end >= n &&
                      end <= (shownSource?.total_lines ?? 1)
                    )
                      open(path, n, end);
                  }}
                >
                  <label>
                    Line
                    <input
                      aria-label="Go to source line"
                      name="line"
                      type="number"
                      min={1}
                      max={shownSource?.total_lines}
                      defaultValue={location.line}
                    />
                  </label>
                  <label>
                    To
                    <input
                      aria-label="Source range end"
                      name="end"
                      type="number"
                      min={1}
                      max={shownSource?.total_lines}
                      placeholder="line"
                    />
                  </label>
                  <Button type="submit" size="sm">
                    Go
                  </Button>
                </form>
                <Button
                  size="sm"
                  disabled={!shownSource}
                  onClick={() => void copy(path, "Source path copied.")}
                >
                  <Copy size={13} />
                  Path
                </Button>
                <Button
                  size="sm"
                  disabled={
                    !shownSource ||
                    range.start < shownSource.start_line ||
                    range.end > shownSource.end_line ||
                    !!shownSource.clipped_lines.length
                  }
                  onClick={() =>
                    void copy(
                      rangeSelection.context === selectionContext && selection
                        ? selection
                        : (shownSource?.lines
                            .slice(
                              range.start - (shownSource?.start_line ?? 1),
                              range.end - (shownSource?.start_line ?? 1) + 1,
                            )
                            .join("\n") ?? ""),
                      "Selected source copied.",
                    )
                  }
                >
                  Copy selection
                </Button>
              </div>
              <QueryState query={source}>
                {(data) => (
                  <>
                    <div className={styles.fileMeta}>
                      <span>
                        {data.language} · {data.category} ·{" "}
                        {data.size_bytes.toLocaleString()} bytes
                      </span>
                      <span>
                        {[
                          "python",
                          "javascript",
                          "typescript",
                          "sql",
                          "json",
                          "markdown",
                        ].includes(data.language)
                          ? "Syntax highlighting"
                          : "Plain-text fallback"}
                      </span>
                      <span>
                        {data.complete
                          ? `Complete available file · ${data.total_lines} lines`
                          : `Bounded range ${data.start_line}–${data.end_line} of ${data.total_lines} lines`}
                      </span>
                    </div>
                    {data.clipped_lines.length > 0 && (
                      <p role="status">
                        Long lines clipped at 4,096 characters:{" "}
                        {data.clipped_lines.join(", ")}. Copy is disabled; these
                        are incomplete displayed lines.
                      </p>
                    )}
                    {data.lines.length === 0 ? (
                      <p role="status" className="p-6">
                        This stored file is empty. There are no source lines to
                        display.
                      </p>
                    ) : (
                      <Editor
                        code={data.lines.join("\n")}
                        path={path}
                        language={data.language}
                        startLine={data.start_line}
                        workspace
                        wrap={wrap}
                        fontSize={font}
                        selectedRange={{
                          start: location.line,
                          end: Math.min(location.end, data.end_line),
                        }}
                        onSelection={(first, last, text) => {
                          setRange({
                            start: first,
                            end: last,
                            context: selectionContext,
                          });
                          setSelection(text);
                        }}
                      />
                    )}
                    <footer className={styles.sourceFooter}>
                      <Button
                        disabled={start <= 1}
                        onClick={() => open(path, Math.max(1, start - 160))}
                      >
                        Previous lines
                      </Button>
                      <span>
                        {data.total_lines
                          ? `${range.start}–${range.end} selected`
                          : "Empty file"}
                      </span>
                      <Button
                        disabled={data.end_line >= data.total_lines}
                        onClick={() => open(path, data.end_line + 1)}
                      >
                        Next lines
                      </Button>
                    </footer>
                    <details className={styles.integrity}>
                      <summary>Verified source identity</summary>
                      <code>{data.sha256}</code>
                      <p>
                        Snapshot {version} · Analysis {analysis}. Source
                        rendering is inert and read-only.
                      </p>
                    </details>
                  </>
                )}
              </QueryState>
            </>
          ) : (
            <div className={styles.emptyReading}>
              <span className={styles.eyebrow}>FOLLOW THE IMPLEMENTATION</span>
              {savedLocation && (
                <Button
                  onClick={() => {
                    try {
                      const saved = JSON.parse(savedLocation);
                      if (
                        typeof saved.path === "string" &&
                        saved.path.length <= 500
                      )
                        open(
                          saved.path,
                          Math.max(1, Number(saved.line) || 1),
                          Math.max(1, Number(saved.end) || 1),
                        );
                    } catch {
                      setSavedLocation(null);
                    }
                  }}
                >
                  Resume last source location
                </Button>
              )}
              <h2>
                A source file is only
                <br />
                the beginning.
              </h2>
              <p>
                Start with an actual feature, or unfold the repository tree.
                Source, symbols and relationships stay bound to this version.
              </p>
              <FeatureList topics={features.slice(0, 4)} open={open} />
            </div>
          )}
          <p role="status" className={styles.copyStatus}>
            {copied}
          </p>
        </section>
        {intelligence && !focus && (
          <aside
            className={styles.intelligence}
            aria-label="Contextual source intelligence"
          >
            <nav aria-label="Source intelligence tools">
              {[
                ["outline", "Outline"],
                ["relationships", "Relationships"],
                ["explain", "Explain"],
                ["story", "Walkthrough"],
              ].map(([id, name]) => (
                <button
                  key={id}
                  aria-pressed={panel === id}
                  onClick={() => setPanel(id!)}
                >
                  {name}
                </button>
              ))}
            </nav>
            {panel === "outline" && (
              <>
                <h2>Inside this file</h2>
                {entity && (
                  <details>
                    <summary>Declaration details</summary>
                    <p>
                      {entity.name} · {entity.kind}
                    </p>
                    {typeof entity.attrs.signature === "string" && (
                      <code>{entity.attrs.signature}</code>
                    )}
                    <p>
                      Parser coverage:{" "}
                      {String(
                        entity.attrs.support ??
                          "No structured coverage label recorded",
                      )}
                    </p>
                  </details>
                )}
                {entity && (
                  <Link
                    href={`/projects/${project}/xray?${new URLSearchParams({ analysis, node: entity.id })}`}
                  >
                    Explore dependencies
                  </Link>
                )}
                <p>
                  Actual stored declarations. Highlighting support is broader
                  than parser coverage.
                </p>
                {path && (
                  <QueryState query={outline}>
                    {(data) => (
                      <>
                        <ul className={styles.outline}>
                          {data.items
                            .filter((n) => n.kind !== "file")
                            .map((n) => (
                              <li key={n.id}>
                                <button
                                  aria-current={
                                    entity?.id === n.id ? "true" : undefined
                                  }
                                  onClick={() => selectSymbol(n)}
                                >
                                  <span>{n.kind}</span>
                                  <strong>{n.name}</strong>
                                  <small>
                                    {n.line_start}–{n.line_end ?? n.line_start}
                                  </small>
                                </button>
                                <Link
                                  href={`/projects/${project}/xray?${new URLSearchParams({ analysis, node: n.id })}`}
                                >
                                  Explore dependencies
                                </Link>
                              </li>
                            ))}
                        </ul>
                        {!data.items.some((n) => n.kind !== "file") && (
                          <p>
                            No structured declarations available for this file.
                          </p>
                        )}
                        {data.total > data.items.length && (
                          <p>
                            First {data.items.length} of {data.total}{" "}
                            declarations; use symbol search for further results.
                          </p>
                        )}
                        <p>{data.coverage}</p>
                      </>
                    )}
                  </QueryState>
                )}
              </>
            )}
            {panel === "relationships" && (
              <>
                <h2>Connected source</h2>
                <p>
                  {entity?.name ?? "Select a source entity"} · Directed stored
                  relationships
                </p>
                <select
                  aria-label="Reference direction"
                  value={direction}
                  onChange={(e) => setDirection(e.target.value)}
                >
                  <option value="in">Incoming</option>
                  <option value="out">Outgoing</option>
                  <option value="both">Both directions</option>
                </select>
                <QueryState query={related}>
                  {(data) => (
                    <>
                      <ul className={styles.relationships}>
                        {data.edges.map((edge) => {
                          const id =
                              edge.source === entity?.id
                                ? edge.target
                                : edge.source,
                            n = data.nodes.find((n) => n.id === id);
                          return (
                            <li key={edge.id}>
                              <span>
                                {edge.source === entity?.id
                                  ? "Outgoing →"
                                  : "← Incoming"}{" "}
                                {edge.kind}
                              </span>
                              <button
                                disabled={!n?.path}
                                onClick={() =>
                                  n &&
                                  open(
                                    n.path!,
                                    n.line_start ?? 1,
                                    n.line_end ?? n.line_start ?? 1,
                                    n.id,
                                  )
                                }
                              >
                                {n?.name ?? id}
                              </button>
                              <small>
                                Evidence:{" "}
                                {String(edge.evidence?.method ?? "unspecified")}
                                {Boolean(edge.evidence?.path) &&
                                  ` · ${edge.evidence.path}:${edge.evidence.line ?? "—"}`}
                              </small>
                            </li>
                          );
                        })}
                      </ul>
                      {!data.edges.length && (
                        <p>
                          No resolved relationships in this bounded scope.
                          Dynamic or unsupported references may be unresolved.
                        </p>
                      )}
                      {data.truncated && (
                        <p>
                          Results bounded to 60 entities. Continue in Project
                          X-Ray.
                        </p>
                      )}
                    </>
                  )}
                </QueryState>
                <details>
                  <summary>
                    Stored source findings ({pathFindings.length} in loaded
                    report)
                  </summary>
                  {pathFindings.map((f) => (
                    <article key={f.id}>
                      <h3>{f.title}</h3>
                      <p>
                        {f.severity} · {f.confidence} · static indicator
                      </p>
                      <p>{f.description}</p>
                      <p>{f.recommendation}</p>
                    </article>
                  ))}
                </details>
                <Button
                  disabled={!shownSource}
                  onClick={() =>
                    void copy(
                      `Review this immutable source without assuming runtime behavior. Project ${project}; snapshot ${version}; analysis ${analysis}; file ${path}; SHA-256 ${shownSource?.sha256}. Selected lines ${range.start}-${range.end}. Findings in loaded report: ${pathFindings.map((f) => f.title + ": " + f.recommendation).join("; ") || "none loaded"}. Verify evidence and propose a minimal change with tests in the external authorized coding environment. Do not claim developer motives or execute imported commands.`,
                      "Source-grounded review prompt copied.",
                    )
                  }
                >
                  Copy coding-agent review prompt
                </Button>
              </>
            )}
            {panel === "explain" && (
              <>
                <h2>Understand this source</h2>
                <p>
                  Explanations use bounded source excerpts. Select a range for
                  focused detail.
                </p>
                <label>
                  Explanation depth
                  <select
                    value={level}
                    onChange={(e) =>
                      setLevel(e.target.value as CodeContext["level"])
                    }
                  >
                    <option value="beginner">Beginner</option>
                    <option value="developer">Developer</option>
                    <option value="advanced">Advanced</option>
                  </select>
                </label>
                <label>
                  Explain
                  <select
                    value={kind}
                    onChange={(e) =>
                      setKind(e.target.value as CodeContext["code_kind"])
                    }
                  >
                    {[
                      "file",
                      "function",
                      "class",
                      "selection",
                      "walkthrough",
                      "interview",
                    ].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
                {kind === "selection" && (
                  <p>
                    Lines {range.start}–{range.end}; select at most 80 lines.
                    Clipped lines cannot be explained as complete source.
                  </p>
                )}
                {!explanationEntity && (
                  <p>Select a supported {kind} declaration in the outline.</p>
                )}
                {explanationEntity && (
                  <SourceInspector
                    key={`${analysis}:${path}:${explanationEntity.id}:${kind}:${level}:${kind === "selection" ? `${range.start}:${range.end}` : ""}`}
                    project={project}
                    version={version}
                    analysis={analysis}
                    entity={explanationEntity}
                    available={availability.data?.available ?? false}
                    checking={availability.isFetching}
                    refresh={() => void availability.refetch()}
                    codeContext={context}
                    initialQuestion={
                      kind === "interview"
                        ? "Give a source-specific interview study question and a supported answer."
                        : kind === "walkthrough"
                          ? "Walk through the important visible implementation steps and cite each source range."
                          : `Explain this ${kind}: its purpose, important logic and useful next source to read.`
                    }
                    onEvidence={(e) =>
                      open(e.path, e.start_line, e.end_line, e.symbol_id)
                    }
                  />
                )}
              </>
            )}
            {panel === "story" && (
              <>
                <h2>Follow the implementation</h2>
                <p>
                  Static educational source ordering, not an observed execution
                  trace.
                </p>
                {topic ? (
                  <>
                    <h3>{topic.title}</h3>
                    <ol className={styles.story}>
                      {topic.steps.map((step, index) => (
                        <li key={step.id}>
                          <span>{String(index + 1).padStart(2, "0")}</span>
                          <div>
                            <strong>{step.title}</strong>
                            <p>{step.explanation}</p>
                            {step.evidence.map((e) => (
                              <button
                                key={`${e.symbol_id}:${e.line}`}
                                onClick={() =>
                                  open(
                                    e.path,
                                    e.line ?? 1,
                                    e.line ?? 1,
                                    e.symbol_id,
                                  )
                                }
                              >
                                {e.path}:{e.line ?? "—"}
                              </button>
                            ))}
                            {step.uncertainty && (
                              <small>{step.uncertainty}</small>
                            )}
                          </div>
                        </li>
                      ))}
                    </ol>
                  </>
                ) : (
                  <>
                    <p>
                      Select an evidence-backed feature, or inspect declarations
                      in source order.
                    </p>
                    <FeatureList topics={features} open={open} />
                    <ol className={styles.story}>
                      {symbols
                        .filter((n) => n.kind !== "file")
                        .slice(0, 20)
                        .map((n, i) => (
                          <li key={n.id}>
                            <span>{i + 1}</span>
                            <button onClick={() => selectSymbol(n)}>
                              {n.name} · line {n.line_start}
                            </button>
                          </li>
                        ))}
                    </ol>
                  </>
                )}
              </>
            )}
          </aside>
        )}
      </div>
      <section className={styles.comparison}>
        <Button aria-expanded={compare} onClick={() => setCompare(!compare)}>
          Compare repository snapshots
        </Button>
        {compare && <Comparison projectId={project} />}
      </section>
    </>
  );
}

function parsePaths(value: string | null): string[] {
  try {
    const parsed = JSON.parse(value ?? "[]");
    return Array.isArray(parsed)
      ? parsed
          .filter((p): p is string => typeof p === "string" && p.length <= 500)
          .slice(0, 12)
      : [];
  } catch {
    return [];
  }
}
