"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, BookOpen, Check, Compass } from "lucide-react";
import Link from "next/link";
import {useSearchParams} from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { useSession } from "@/components/providers";
import { Button } from "@/components/ui/primitives";
import { understandingApi, type Level, type Reference, type TeachingContext, type Topic, type Understanding } from "@/lib/api/understanding";
import { usePreference } from "@/lib/storage";
import styles from "./story.module.css";

const categories = [
  ["overview", "Project story"], ["architecture", "Architecture"], ["technology", "Technologies"],
  ["structure", "Important files"], ["feature", "Features & pathways"],
] as const;
const concept: Record<string, string> = {
  overview: "Documentation describes the intended product. Source declarations show what is present; neither proves successful execution.",
  architecture: "A module is a group of related code. A directory can suggest a responsibility without being a separate running service.",
  technology: "A dependency is software this project declares or imports. Configuration and actual runtime use need their own evidence.",
  structure: "An entry point starts a supported program or task. Configuration, source, tests and documentation play different roles.",
  feature: "A function or route is a piece of implementation. Follow its recorded relationships to study how it may fit together.",
};

export function UnderstandingStory({ project, version, analysis, learning, renderWorkspace }: {
  project: string; version: string; analysis: string; learning: boolean;
  renderWorkspace(focus: string, teaching: TeachingContext): ReactNode;
}) {
  const query = useQuery({ queryKey: ["understanding", project, version, analysis],
    queryFn: ({ signal }) => understandingApi.context(project, version, analysis, signal) });
  const incoming = useSearchParams();
  if (query.isPending) return <p role="status">Reading the selected source analysis...</p>;
  if (query.isError) return <p role="alert">The selected understanding context could not be verified. Source inspection remains available from the repository.</p>;
  if (query.data.version_id !== version || query.data.analysis_id !== analysis) return <p role="alert">The understanding response belongs to another source version.</p>;
  return <Story key={`${version}:${analysis}:${incoming.get("guide_cue") ? `${incoming.get("guide_cue")}:${incoming.get("topic")}:${incoming.get("step")}` : "manual"}`} project={project} version={version} analysis={analysis}
    view={query.data} learning={learning} renderWorkspace={renderWorkspace} />;
}

function Story({ project, version, analysis, view, learning, renderWorkspace }: {
  project: string; version: string; analysis: string; view: Understanding; learning: boolean;
  renderWorkspace(focus: string, teaching: TeachingContext): ReactNode;
}) {
  const { session } = useSession();
  const [reviewed, setReviewed] = usePreference(`bs.learning.${session?.userId}.${project}.${analysis}.phase6`);
  const [resume, setResume] = usePreference(`bs.learning.resume.${session?.userId}.${project}.${version}.${analysis}`);
  const incoming=useSearchParams();
  const [chosen, setChosen] = useState(incoming.get("topic")??view.topics.find(t=>t.evidence.some(e=>e.symbol_id===incoming.get("node")))?.id??"");
  const [level, setLevel] = useState<Level>("beginner");
  const [stepId, setStep] = useState(incoming.get("step")??"");
  const [referenceFocus, setReferenceFocus] = useState<Reference>();
  const [present, setPresent] = useState(false);
  const cueTopic = incoming.get("topic"), cueStep = incoming.get("step"), guideCue = incoming.get("guide_cue");
  useEffect(() => {
    if (!guideCue) return;
    const next = view.topics.find(item => item.id === cueTopic);
    if (!next || (cueStep && !next.steps.some(item => item.id === cueStep))) return;
    window.dispatchEvent(new CustomEvent("buildsphere:guide-focus-applied", {detail:{topic:next.id,step:cueStep,cue:guideCue,at:performance.now()}}));
  }, [view, cueTopic, cueStep, guideCue]);
  const topic = view.topics.find(item => item.id === chosen || !chosen && item.id === resume) ?? view.topics[0];
  if (!topic) return <p>No supported understanding topics are available in this analysis.</p>;
  const completed = new Set((reviewed ?? "").split("\n").filter(Boolean));
  const step = topic.steps.find(item => item.id === stepId) ?? topic.steps[0];
  const focus = referenceFocus?.symbol_id ?? step?.entity_id ?? topic.evidence[0]?.symbol_id ?? "";
  const focusedReference = referenceFocus ?? (step?.evidence ?? topic.evidence).find(ref => ref.symbol_id === focus);
  const purpose = present ? "interview" : learning ? "lesson" : step ? "workflow" : topic.category === "technology" ? "technology" : topic.category === "feature" ? "feature" : "overview";
  const prompt = present
    ? `Help me explain ${topic.title} from these sources. Give a project-specific study question and a cited answer; developer motives and personal contributions are unknown.`
    : `Explain ${topic.title}${step ? `, focusing on ${step.title}` : ""} at ${level} depth. Name the supporting source and distinguish documentation, declarations and unknown runtime behavior.`;
  const teaching: TeachingContext = { topicId: topic.id, stepId: step?.evidence.length ? step.id : undefined,
    purpose, level, prompt: prompt.slice(0, 500), lineHint: focusedReference?.line ?? undefined };
  function publishSelection(next: Topic, stepId = "") {
    const url = new URL(window.location.href);
    url.searchParams.set("version", version); url.searchParams.set("analysis", analysis); url.searchParams.set("topic", next.id);
    const selected = next.steps.find(item => item.id === stepId);
    if (stepId) url.searchParams.set("step", stepId); else url.searchParams.delete("step");
    const node = selected?.entity_id ?? next.evidence[0]?.symbol_id;
    if (node) url.searchParams.set("node", node); else url.searchParams.delete("node");
    for (const key of ["guide_cue", "file", "line", "end", "relationship"]) url.searchParams.delete(key);
    window.history.replaceState(null, "", url);
  }
  function choose(next: Topic) { setChosen(next.id); setResume(next.id); setStep(""); setReferenceFocus(undefined); setPresent(false); publishSelection(next); }
  function chooseStep(id: string) { if (!topic) return; setStep(id); setReferenceFocus(undefined); publishSelection(topic, id); }
  const stepIndex = topic.steps.findIndex(item => item.id === step?.id);
  return <div className={styles.experience}>
    {view.analysis_current === false && <p role="status">This stored analysis predates the current parser. Reanalyze this source version from the repository to apply extraction corrections.</p>}
    <div className={styles.intro}>
      <div><p>{learning ? "A source-backed learning journey" : "Follow the evidence. Understand the system."}</p>
        <h2>{learning ? "Learn through the source." : "See how the project fits together."}</h2></div>
      <Link href={`/projects/${project}/${learning ? "understand" : "learn"}?${new URLSearchParams({ version })}`}>
        {learning ? <Compass size={18} aria-hidden /> : <BookOpen size={18} aria-hidden />}{learning ? "Open understanding workspace" : "Learn this source version"}
      </Link>
    </div>
    <nav className={styles.chapters} aria-label="Understanding chapters">
      {categories.filter(([id]) => view.topics.some(item => item.category === id)).map(([id, label]) =>
        <button key={id} aria-pressed={topic.category === id} onClick={() => choose(view.topics.find(item => item.category === id)!)}>{label}</button>)}
    </nav>
    <div className={styles.narrative}>
      <aside className={styles.outline} aria-label={learning ? "Learning modules" : "Topics in this chapter"}>
        <p>{learning ? "Explore, practise, return." : categories.find(([id]) => id === topic.category)?.[1]}</p>
        <ol>{view.topics.filter(item => learning || item.category === topic.category).map(item => <li key={item.id}>
          <button aria-pressed={topic.id === item.id} onClick={() => choose(item)}>
            <span>{item.title}</span>{completed.has(item.id) && <Check size={15} aria-label="Marked reviewed" />}
          </button></li>)}</ol>
        {learning && <p>Review markers are saved in this browser for your identity and selected analysis. They do not prove understanding.</p>}
      </aside>
      <section className={styles.explanation} aria-labelledby="understanding-topic">
        <header><div><p>{topic.basis}</p><h2 id="understanding-topic">{topic.title}</h2></div>
          <label>Explanation depth<select aria-label="Explanation depth" value={level} onChange={event => setLevel(event.target.value as Level)}>
            <option value="beginner">Beginner</option><option value="developer">Developer</option><option value="advanced">Advanced</option>
          </select></label></header>
        <p className={styles.description}>{topic.description}</p>
        <Link href={`/projects/${project}/xray?${new URLSearchParams({analysis,mode:"Product",topic:topic.id,...(focus?{node:focus}:{}),...(step?{step:step.id}:{})})}`}>Explore this context in Project X-Ray</Link>
        {renderWorkspace(focus, teaching)}
        {Array.isArray(topic.details.documentation_excerpts) && topic.details.documentation_excerpts.length > 0 && <details className={styles.depth}>
          <summary>Read the project’s own description</summary>
          {topic.details.documentation_excerpts.map((item: { path: string; line: number; text: string }) => <blockquote key={`${item.path}:${item.line}`}>
            <p>Documentation excerpt, not verified implementation.</p><p>{item.text}</p><p>{item.path}:{item.line}</p>
          </blockquote>)}
        </details>}
        {level === "beginner" && <div className={styles.depth}><h3>Start with the idea</h3><p>General software concept</p><p>{concept[topic.category]}</p><p>Learning objective: locate the supporting source and explain what it establishes in your own words.</p></div>}
        {level === "developer" && <div className={styles.depth}><h3>Follow the implementation</h3>
          <p>Inspect the declarations below, their interfaces and the recorded neighboring relationships. Separate imported or declared technology from configured runtime services.</p>
          <ul>{topic.evidence.map(ref => <li key={ref.symbol_id}>{ref.path}{ref.line ? `:${ref.line}` : ""}</li>)}</ul>
          {topic.details.declarations instanceof Array && topic.details.declarations.map((item: { name: string; constraint: string; path: string }) => <p key={`${item.name}:${item.path}`}>{item.name} {item.constraint} — declared in {item.path}</p>)}
        </div>}
        {level === "advanced" && <div className={styles.depth}><h3>Examine the boundaries</h3><p>{topic.limitations}</p>
          <p>Study incoming relationships as possible change-impact leads. Static adjacency does not prove affected runtime behavior; establish dynamic dispatch, configuration and tests separately.</p>
          <p>Original design motivations, developer contributions and production performance cannot be inferred from these declarations.</p></div>}
        {topic.steps.length > 0 && <div className={styles.pathway}>
          <h3>Explanatory pathway</h3><p>Static source relationships, not an execution trace. Ordering guides study.</p>
          <ol>{topic.steps.map((item, index) => <li key={item.id}><button aria-pressed={step?.id === item.id} onClick={() => chooseStep(item.id)}>
            <span>{index + 1}</span><span>{item.title}<small>{item.classification.replaceAll("_", " ")}</small></span>
          </button></li>)}</ol>
          {step && <div role="region" aria-label="Selected explanation step"><h4>{step.title}</h4><p>{step.explanation}</p><p>{step.uncertainty}</p>
            <div className={styles.controls}>{step.evidence.map((ref, index) => <Button key={`${ref.symbol_id}:${index}`} onClick={() => setReferenceFocus(ref)}>Inspect {ref.path}{ref.line ? `:${ref.line}` : ""}</Button>)}</div></div>}
          <div className={styles.controls}><Button disabled={stepIndex <= 0} onClick={() => chooseStep(topic.steps[stepIndex - 1]!.id)}><ArrowLeft size={16} />Previous step</Button>
            <Button disabled={stepIndex >= topic.steps.length - 1} onClick={() => chooseStep(topic.steps[stepIndex + 1]!.id)}>Next step<ArrowRight size={16} /></Button></div>
        </div>}
        {!topic.evidence.length && <p role="status">This topic has no directly available source excerpt. Purpose, users or missing implementation remain unknown.</p>}
        <p className={styles.limitation}>{topic.limitations}</p>
        <div className={styles.controls}>
          <Button aria-pressed={present} onClick={() => setPresent(value => !value)}>Prepare to explain this project</Button>
          {learning && <Button onClick={() => { const next = new Set(completed); if (next.has(topic.id)) next.delete(topic.id); else next.add(topic.id); setReviewed([...next].join("\n")); }}>{completed.has(topic.id) ? "Mark unread" : "Mark reviewed"}</Button>}
        </div>
        {present && <div className={styles.depth}><h3>Explain with evidence</h3><p>Introduce what the sources establish, explain an observed technology role, then walk through a supported declaration. State what you cannot establish.</p><p>Study question: which source supports {topic.title}, and what does it leave uncertain?</p><p>Use the contextual local-AI question above for a cited interpretation. This does not establish your personal contribution or the original developer&apos;s reasons.</p></div>}
        {learning && topic.evidence.length > 0 && <Comprehension key={topic.id} project={project} version={version} analysis={analysis} topic={topic.id} />}
      </section>
    </div>
    <div className={styles.disclosure}><div><p>Selected graph: {view.counts.graph_nodes?.toLocaleString()} stored entities and {view.counts.graph_edges?.toLocaleString()} relationships. The scene is a bounded excerpt.</p><p>{view.source_scope}</p></div>
      <Link href={`/projects/${project}/repository?${new URLSearchParams({ analysis })}`}>Browse the source inventory and full available reports</Link></div>
    <details className={styles.coverage}><summary>Coverage and unknown behavior</summary><ul>{view.unknowns.map(item => <li key={item}>{item}</li>)}</ul>
      {view.coverage.by_support !== null && typeof view.coverage.by_support === "object" && <ul>{Object.entries(view.coverage.by_support).map(([kind, count]) => <li key={kind}>{kind.replaceAll("_", " ")}: {String(count)} analyzed files</li>)}</ul>}
      {Array.isArray(view.coverage.diagnostics) && <ul>{view.coverage.diagnostics.map((item: { path: string; error: string }) => <li key={item.path}>{item.path}: {item.error}</li>)}</ul>}
      <p>Source types, grammar diagnostics, skipped files and unsupported languages are disclosed in the selected analysis reports. An AI explanation does not extend parser coverage.</p></details>
  </div>;
}

function Comprehension({ project, version, analysis, topic }: { project: string; version: string; analysis: string; topic: string }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ["understanding-check", project, version, analysis, topic],
    queryFn: ({ signal }) => understandingApi.check(project, version, analysis, topic, signal), enabled: open, retry: false });
  const answer = useMutation({ mutationFn: (id: string) => understandingApi.answer(project, version, analysis, topic, id) });
  return <section className={styles.practice} aria-label="Optional comprehension check">
    <Button onClick={() => setOpen(value => !value)} aria-expanded={open}>Check your understanding</Button>
    {open && <div>{query.isPending && <p role="status">Preparing a source-backed check...</p>}
      {query.isError && <p role="status">No unambiguous supported check is available for this topic.</p>}
      {query.data && <><h3>{query.data.question}</h3><div className={styles.controls}>{query.data.options.map(option => <Button key={option.id} disabled={answer.isPending} onClick={() => answer.mutate(option.id)}>{option.label}</Button>)}</div><p>{query.data.note}</p></>}
      {answer.isError && <p role="alert">This answer could not be checked against the selected source.</p>}
      {answer.data && <div role="status"><p>{answer.data.correct ? "Correct source location." : "Inspect the source and try again."} {answer.data.feedback}</p>
        <pre tabIndex={0} aria-label="Practice source evidence">{answer.data.evidence.lines.map((line, index) => `${answer.data!.evidence.start_line + index}  ${line}`).join("\n")}</pre></div>}</div>}
  </section>;
}
