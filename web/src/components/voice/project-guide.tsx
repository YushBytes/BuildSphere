"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useId } from "react";
import { Mic, Square, Pause, Play, RotateCcw, ArrowUpRight } from "lucide-react";
import { Button } from "@/components/ui/primitives";
import type { GuideSelection } from "@/lib/api/guide";
import { useProjectGuide } from "./use-guide";
import styles from "./project-guide.module.css";

const AudioLens = dynamic(() => import("./orb"), { ssr: false });
const labels: Record<string, string> = {
  ready: "Ready when you are", requesting: "Waiting for permission", listening: "Listening",
  transcribing: "Transcribing your recording", thinking: "Reading the source", preparing: "Preparing speech",
  speaking: "Speaking", paused: "Playback paused", cancelled: "Stopped", unavailable: "Speech unavailable", error: "Needs attention",
};

export function ProjectGuide({ projectId, selection, locationKey }: {
  projectId: string; selection: GuideSelection; locationKey: string;
}) {
  const guide = useProjectGuide(projectId, selection, locationKey);
  const id = useId();
  const busy = ["requesting", "listening", "transcribing", "thinking", "preparing", "speaking", "paused"].includes(guide.phase);
  const source = guide.context.data?.selection;
  const speech = guide.context.data?.speech;
  return <section className={styles.guide} aria-label="Voice project guide" data-guide-phase={guide.phase}>
    <div className={styles.stage}>
      <div className={styles.lens}><AudioLens store={guide.signalStore} phase={guide.phase} motion={guide.motion} /></div>
      <div className={styles.caption}><span className={styles.contextLabel}>Local project guide</span>
        <h2>{labels[guide.phase]}</h2>
        <p className={styles.source}>{source ? `${source.path} · ${source.node_name}` : "Select an analysed source to begin"}</p>
      </div>
    </div>
    <p role="status" className={styles.status}>{guide.notice}</p>
    {guide.context.isPending && <p>Checking the selected source…</p>}
    {guide.context.error && <p role="alert">{guide.context.error.message}</p>}
    {guide.error && <p role="alert" className={styles.error}>{guide.error}</p>}
    {speech && (!speech.stt.available || !speech.tts.available) && <p className={styles.status}>
      {!speech.stt.available && "Recording transcription is unavailable. "}
      {!speech.tts.available && "Spoken playback is unavailable. "}You can still ask and read verified answers.
    </p>}
    <div className={styles.transport}>
      {guide.phase === "listening" ? <Button variant="primary" onClick={() => void guide.finishRecording()}><Square size={16} aria-hidden />Finish recording</Button>
        : <Button disabled={!source || !speech?.stt.available || busy} onClick={() => void guide.record()}><Mic size={16} aria-hidden />Record question</Button>}
      <Button disabled={!busy} onClick={() => guide.stop()}><Square size={16} aria-hidden />Stop</Button>
      {guide.phase === "speaking" && <Button onClick={guide.pause}><Pause size={16} aria-hidden />Pause</Button>}
      {guide.phase === "paused" && <Button onClick={() => void guide.resume()}><Play size={16} aria-hidden />Resume</Button>}
      {guide.plan && <Button disabled={busy} onClick={guide.replay}><RotateCcw size={16} aria-hidden />Replay</Button>}
    </div>
    <form className={styles.composer} onSubmit={event => { event.preventDefault(); void guide.ask(); }}>
      <label htmlFor={id}>Your question <span>Review the transcript before sending</span></label>
      <textarea id={id} rows={3} maxLength={500} value={guide.question} onChange={event => guide.setQuestion(event.target.value)}
        placeholder="Explain this function, or ask where authentication is implemented…" />
      <div className={styles.submit}>
        <label>Explanation depth <select value={guide.level} onChange={event => guide.setLevel(event.target.value as typeof guide.level)}>
          <option value="beginner">Beginner</option><option value="developer">Developer</option><option value="advanced">Advanced</option>
        </select></label>
        <Button variant="primary" type="submit" disabled={!source || busy || guide.question.trim().length < 4}>Ask guide<ArrowUpRight size={16} aria-hidden /></Button>
      </div>
    </form>
    <details className={styles.details}><summary>Playback and context settings</summary>
    <div className={styles.preferences}>
      <label><input type="checkbox" checked={guide.speak} onChange={e => guide.setSpeak(e.target.checked)} />Speak answers</label>
      <label><input type="checkbox" checked={guide.muted} onChange={e => guide.setMuted(e.target.checked)} />Mute playback</label>
      <label><input type="checkbox" checked={guide.follow} onChange={e => guide.setFollow(e.target.checked)} />Follow source cues</label>
      <label><input type="checkbox" checked={guide.motion} onChange={e => guide.setMotion(e.target.checked)} />Animate guide visuals</label>
      <label><input type="checkbox" checked={guide.includeHistory} onChange={e => guide.setIncludeHistory(e.target.checked)} />Include recent turns</label>
    </div>
    </details>
    {guide.plan && <div className={styles.answer} aria-label="Verified answer">
      <h3>AI interpretation · cited source</h3>
      {guide.plan.segments.map(segment => <div key={segment.id} data-guide-segment={segment.id} data-active={guide.segmentId === segment.id}>
        {segment.kind !== "claim" && <span className={styles.eyebrow}>{segment.kind === "reference_glossary" ? "Reference glossary" : segment.kind === "reading_action" ? segment.origin === "structured_reading_target" ? "Reading action · validated target" : "Suggested reading" : "Source limitation"}</span>}
        <p>{segment.text}</p>{segment.cue && <Link href={segment.cue.url}>{segment.cue.path}:{segment.cue.start_line}–{segment.cue.end_line}</Link>}
      </div>)}
      {guide.plan.result.uncertainty && <p className={styles.status}>{guide.plan.result.uncertainty}</p>}
    </div>}
    <details className={styles.details}><summary>Conversation & privacy</summary>
      <p>Recording starts only when you choose Record. Audio is processed locally and is not saved by the guide. The edited question and verified answer use existing project task retention. Visible conversation and playback buffers are held in this tab.</p>
      <p>Stop ends recording and playback immediately and requests cancellation of the AI answer. A native speech operation already running may finish locally; its stale output is discarded.</p>
      {guide.transcript.map(turn => <article key={turn.id}><h4>{turn.question}</h4><p>{turn.answer}</p><small>{turn.path}</small></article>)}
      <Button onClick={guide.clear}>Clear visible conversation</Button>
    </details>
    <details className={styles.details}><summary>Measured response timings</summary>
      <p>Browser timing includes polling and local processing. Source cues follow validated speech segments; word-level alignment is unavailable.</p>
      <dl>{Object.entries(guide.metrics).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value == null ? "Unavailable" : `${Math.round(value)} ms`}</dd></div>)}</dl>
    </details>
  </section>;
}
