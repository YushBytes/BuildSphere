"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileArchive, FolderOpen, GitBranch } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useRef, useState } from "react";

import { useSession, useWorkspace } from "@/components/providers";
import { platform } from "@/lib/api/endpoints";
import type { ImportRun } from "@/lib/api/types";
import { formatBytes } from "@/lib/format";
import { useProjects } from "@/lib/hooks";

import { ImportProgress, type ImportLocation } from "./import-progress";
import {
  githubRepository, importError, selectFolder, sourceName, submitSource,
  type Attempt, type ImportMode, type ImportSource,
} from "./import-source";
import styles from "./import.module.css";

const methods = [
  { mode: "github", label: "GitHub", icon: GitBranch },
  { mode: "archive", label: "ZIP archive", icon: FileArchive },
  { mode: "folder", label: "Local folder", icon: FolderOpen },
] as const;
const idPattern = /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i;

export function FocusedImport() {
  const { session, loading } = useSession();
  const { current, loading: workspaceLoading, error: workspaceError, refetch } = useWorkspace();
  if (loading) return <p role="status">Checking your session…</p>;
  if (!session?.userId) return <Link className="fc-primary" href="/sign-in">Sign in to import</Link>;
  if (workspaceLoading) return <p role="status">Loading your workspace…</p>;
  if (workspaceError) return <div role="alert"><p>Your workspace could not be loaded.</p><button className="fc-secondary" type="button" onClick={refetch}>Reload workspace</button></div>;
  if (!current) return <section className={styles.intro}>
    <h1>Import a project</h1>
    <p className="fc-muted">Choose or create a workspace first.</p>
    <Link className="fc-secondary" href="/projects">Open projects</Link>
  </section>;
  return <ImportWorkspace key={session.userId + ":" + current.organization.id}
    userId={session.userId} organization={current.organization.id} />;
}

function ImportWorkspace({ organization, userId }: { organization: string; userId: string }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const client = useQueryClient();
  const [mode, setMode] = useState<ImportMode>("github");
  const [url, setUrl] = useState("");
  const [revision, setRevision] = useState("");
  const [credential, setCredential] = useState("");
  const [name, setName] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [target, setTarget] = useState(() => {
    const project = params.get("project") ?? "";
    return idPattern.test(project) ? project : "";
  });
  const [error, setError] = useState("");
  const [initial, setInitial] = useState<ImportRun>();
  const [location, setLocation] = useState<ImportLocation | null>(() => {
    const project = params.get("project") ?? "";
    const id = params.get("run") ?? "";
    return idPattern.test(project) && idPattern.test(id) ? { project, id } : null;
  });

  const guard = useRef(false);
  const attempt = useRef<Attempt | null>(null);
  const [created, setCreated] = useState<{ id: string; name: string } | null>(null);
  const projects = useProjects();
  const credentials = useQuery({
    queryKey: ["focused-import-credentials", userId, target],
    enabled: Boolean(target && mode === "github"),
    queryFn: ({ signal }) => platform.projectSecrets(target, signal),
    retry: false,
  });
  const availableCredentials = credentials.data?.items.filter((item) =>
    item.purpose === "repository" && item.state === "active" && !item.environment_id) ?? [];

  const start = useMutation({
    mutationFn: async (source: ImportSource) => {
      let project = target || created?.id;
      if (!project) {
        const record = await platform.createProject(organization, { name: (name.trim() || sourceName(source)).slice(0, 200) });
        project = record.id;
        setCreated({ id: record.id, name: record.name });
        void client.invalidateQueries({ queryKey: ["projects", organization] });
      }
      attempt.current ??= { key: crypto.randomUUID() };
      const run = await submitSource(project, source, attempt.current);
      return { project, run };
    },
    onSuccess: ({ project, run }) => {
      setInitial(run);
      setLocation({ project, id: run.id });
      setFiles([]);
      router.replace(`${pathname}?${new URLSearchParams({ project, run: run.id })}`, { scroll: false });
    },
    onSettled: () => { guard.current = false; },
  });

  function changed() {
    attempt.current = null;
    setError("");
    start.reset();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (guard.current) return;
    setError("");
    try {
      let source: ImportSource;
      if (mode === "github") {
        if (credential && !availableCredentials.some((item) => item.reference === credential)) {
          throw new Error("Choose an active repository credential for the selected project.");
        }
        source = { mode, url: githubRepository(url), ref: revision.trim(), credential };
      } else if (mode === "archive") {
        const file = files[0];
        if (!file?.size || !/\.zip$/i.test(file.name)) throw new Error("Choose a non-empty ZIP archive.");
        source = { mode, file };
      } else {
        const selected = selectFolder(files);
        if (!selected.length) throw new Error("Choose a folder containing source files.");
        source = { mode, files: selected };
      }
      guard.current = true;
      start.mutate(source);
    } catch (reason) {
      setError(importError(reason, "The selected source could not be submitted."));
    }
  }

  if (location) return <ImportProgress key={location.id} location={location} initial={initial} userId={userId} onChangeSource={() => {
    setTarget(location.project);
    setLocation(null);
    setInitial(undefined);
    setFiles([]);
    changed();
    router.replace(pathname, { scroll: false });
  }} />;

  const selected = mode === "folder" ? selectFolder(files) : files;
  const selectedBytes = selected.reduce((total, file) => total + file.size, 0);
  return (
    <section className={styles.layout} aria-labelledby="import-heading">
      <div className={styles.intro}>
        <p className="fc-eyebrow">Project guide</p>
        <h1 id="import-heading">Bring your own code</h1>
        <p className="fc-muted">BuildSphere reads your files to explain what the project does and how its parts fit together.</p>
        <div className={styles.flow} aria-label="Import, analyze, understand">
          <span><strong>Import</strong><small>Choose your source</small></span>
          <span><strong>Analyze</strong><small>Read files and find relationships</small></span>
          <span><strong>Understand</strong><small>Explore your guide and follow the evidence</small></span>
        </div>
      </div>
      <form className={styles.form} onSubmit={submit} aria-busy={start.isPending}>
        <fieldset disabled={start.isPending}>
          <legend>Source type</legend>
          <div className={styles.methods}>
            {methods.map(({ mode: value, label, icon: Icon }) => <label key={value}>
              <input type="radio" name="source-type" checked={mode === value}
                onChange={() => { setFiles([]); setMode(value); changed(); }} />
              <Icon size={19} aria-hidden /> {label}
            </label>)}
          </div>
          {mode === "github" ? <>
            <label className={styles.field}>GitHub repository URL
              <input type="url" required spellCheck={false} autoComplete="off" maxLength={180} inputMode="url"
                placeholder="https://github.com/owner/repository" value={url}
                onChange={(event) => { setUrl(event.target.value); changed(); }} />
            </label>
            <details className={styles.details}>
              <summary>Repository settings</summary>
              <label className={styles.field}>Branch, tag or commit (optional)
                <input maxLength={200} value={revision} autoComplete="off" placeholder="Default branch"
                  onChange={(event) => { setRevision(event.target.value); changed(); }} />
              </label>
              {target ? <label className={styles.field}>Managed repository credential
                <select value={credential} onChange={(event) => { setCredential(event.target.value); changed(); }}>
                  <option value="">Public access</option>
                  {availableCredentials.map((item) => <option key={item.id} value={item.reference}>{item.name}</option>)}
                </select>
                <small>{credentials.isPending ? "Checking configured credentials…" : credentials.isError
                  ? "This session could not list managed credentials." : !availableCredentials.length
                  ? "No project-scoped repository credential is available." : "The server verifies access to the requested revision."}</small>
              </label> : <p className="fc-muted">For a private repository, choose an existing project with an authorized managed credential.</p>}
            </details>
          </> : <>
            <label className={styles.field} key={mode}>{mode === "archive" ? "Choose ZIP archive" : "Choose local project folder"}
              <input type="file" accept={mode === "archive" ? ".zip,application/zip" : undefined}
                multiple={mode === "folder"} {...(mode === "folder" ? { webkitdirectory: "" } : {})}
                onChange={(event) => { setFiles(Array.from(event.target.files ?? [])); changed(); }} />
            </label>
            {mode === "folder" && <p className="fc-muted">Common dependency, cache and credential files are automatically excluded. If your browser cannot select folders, use a ZIP.</p>}
            {selected.length > 0 && <p role="status" className="fc-muted">
              {mode === "archive" ? selected[0]?.name : `${selected.length.toLocaleString()} selected files`}
              {" · "}{formatBytes(selectedBytes)}{mode === "folder" && files.length > selected.length && ` · ${files.length - selected.length} excluded`}
            </p>}
          </>}
          <label className={styles.field}>Save to
            <select value={target} onChange={(event) => { setTarget(event.target.value); setCredential(""); changed(); }}>
              {created
                ? <option value="">Continue in {created.name}</option>
                : <option value="">Create a new project</option>}
              {target && !projects.data?.some((project) => project.id === target) && <option value={target}>Current import project</option>}
              {projects.data?.map((project) => <option value={project.id} key={project.id}>{project.name}</option>)}
            </select>
          </label>
          {projects.isError && <p className="fc-muted">Existing projects could not be loaded. <button className={styles.inline} type="button" onClick={() => void projects.refetch()}>Reload projects</button></p>}
          {!target && !created && <label className={styles.field}>Project name (optional)
            <input value={name} maxLength={200} placeholder="Use the repository or file name"
              onChange={(event) => { setName(event.target.value); changed(); }} />
          </label>}
        </fieldset>
        {(error || start.isError) && <p className={styles.notice} role="alert">
          {error || importError(start.error, "The import could not be confirmed. Check the connection and retry.")}
        </p>}
        <button type="submit" className="fc-primary" disabled={start.isPending}>
          {start.isPending ? "Preparing your import…" : start.isError ? "Retry import" : "Import and analyze"} <ArrowRight size={17} aria-hidden />
        </button>
        <p className={styles.safety}>Static source analysis. Imported code is not run during this step.</p>
      </form>
    </section>
  );
}




