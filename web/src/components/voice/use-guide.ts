"use client";

import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/providers";
import { guideApi, guideSignature, type GuidePlan, type GuideSelection, type GuideSegment } from "@/lib/api/guide";
import { sharedIntelligence, type Job } from "@/lib/api/shared-intelligence";
import { AudioSignalStore, GuidePlayback, MicrophoneTurn } from "@/lib/voice/audio";

export type GuidePhase = "ready" | "requesting" | "listening" | "transcribing" | "thinking" | "preparing" | "speaking" | "paused" | "cancelled" | "unavailable" | "error";
type Metrics = { transcriptionMs?: number; firstTokenMs?: number | null; firstAudioMs?: number;
  answerMs?: number; stopAckMs?: number; cancellationAckMs?: number; ttsMs?: number | null; cueMs?: number };
interface Transcript { id: string; question: string; answer: string; path: string }
const active = (job: Job | null) => Boolean(job && ["pending", "running", "cancelling"].includes(job.status));
const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
const messageOf = (error: unknown) => error instanceof Error ? error.message : "The guide could not complete that action.";

export function useProjectGuide(project: string, selection: GuideSelection, locationKey: string) {
  const router = useRouter();
  const {session} = useSession();
  const signature = guideSignature(selection);
  const context = useQuery({ queryKey: ["voice-context", session?.userId, project, signature],
    queryFn: ({ signal }) => guideApi.context(project, JSON.parse(signature), signal), retry: false });
  const [phase, setPhase] = useState<GuidePhase>("ready");
  const [question, setQuestion] = useState("");
  const [level, setLevel] = useState<"beginner" | "developer" | "advanced">("developer");
  const [follow, setFollow] = useState(true), [speak, setSpeak] = useState(true), [motion, setMotion] = useState(true);
  const [muted, setMuted] = useState(false);
  const [notice, setNotice] = useState("Start a short recording, or type a question about this source.");
  const [error, setError] = useState("");
  const [job, setJob] = useState<Job | null>(null), [plan, setPlan] = useState<GuidePlan | null>(null);
  const [transcript, setTranscript] = useState<Transcript[]>([]);
  const [includeHistory, setIncludeHistory] = useState(true);
  const [segmentId, setSegmentId] = useState("");
  const [metrics, setMetrics] = useState<Metrics>({});
  const signalStore = useMemo(() => new AudioSignalStore(), []);
  const alive = useRef(true), sequence = useRef(0), askedAt = useRef(0);
  const invalidate = useCallback(() => ++sequence.current, []);
  const requests = useRef<AbortController | null>(null), speechRequest = useRef<AbortController | null>(null);
  const recorder = useRef<MicrophoneTurn | null>(null), player = useRef<GuidePlayback | null>(null);
  const currentJob = useRef<Job | null>(null);
  const history = useRef<string[]>([]);
  const audioCache = useRef(new Map<string, Awaited<ReturnType<typeof guideApi.audio>>>());
  const expectedLocation = useRef<string | null>(null);
  const previousContext = useRef({ signature, locationKey, version: selection.version_id, analysis: selection.analysis_id });
  const options = useRef({ follow, speak, muted, motion });
  useEffect(() => { options.current = { follow, speak, muted, motion }; player.current?.setMuted(muted); }, [follow, speak, muted, motion]);
  const measure = useCallback((next: Metrics) => {
    if (!alive.current) return;
    setMetrics(previous => ({ ...previous, ...next }));
    window.dispatchEvent(new CustomEvent("buildsphere:guide-metric", { detail: { ...next, measuredAt: performance.now() } }));
  }, []);

  const playback = useCallback(() => {
    if (!player.current) player.current = new GuidePlayback(signalStore.emit, state => {
      if (alive.current) setPhase(state);
    });
    player.current.setMuted(options.current.muted);
    return player.current;
  }, [signalStore]);

  const cancelBackend = useCallback(async (value: Job | null, cancellationSequence: number) => {
    if (!active(value) || !value) return;
    const start = performance.now();
    try {
      let response = await sharedIntelligence.cancel(project, value.id);
      const until = performance.now() + 12000;
      while (active(response) && performance.now() < until) {
        await wait(350);
        response = await sharedIntelligence.job(project, value.id, new AbortController().signal);
      }
      if (!alive.current || sequence.current !== cancellationSequence) return;
      currentJob.current = response; setJob(response);
      if (response.status === "cancelled") {
        measure({ cancellationAckMs: performance.now()-start });
        setNotice("Playback stopped. Backend response cancellation is confirmed.");
      } else setNotice(active(response) ? "Playback stopped. Backend cancellation is still pending." : "Playback stopped. The backend response had already finished.");
    } catch { if (alive.current && sequence.current === cancellationSequence) setNotice("Playback stopped. Backend cancellation could not be confirmed."); }
  }, [project, measure]);

  const stop = useCallback((message = "Playback and recording stopped.") => {
    const token = ++sequence.current;
    requests.current?.abort(); speechRequest.current?.abort();
    recorder.current?.dispose(); recorder.current = null;
    const latency = player.current?.stop();
    signalStore.emit({ rms: 0, time: 0 });
    if (alive.current) {
      setPhase("cancelled"); setSegmentId(""); setNotice(active(currentJob.current) ? "Playback stopped. Requesting backend cancellation…" : message);
      if (latency !== undefined) measure({ stopAckMs: latency });
    }
    void cancelBackend(currentJob.current, token);
  }, [cancelBackend, measure, signalStore]);

  useLayoutEffect(() => {
    const before = previousContext.current;
    previousContext.current = { signature, locationKey, version: selection.version_id, analysis: selection.analysis_id };
    if (before.signature === signature && before.locationKey === locationKey) return;
    const expected = before.locationKey !== locationKey && expectedLocation.current === locationKey;
    expectedLocation.current = null;
    if (expected && (!selection.version_id || selection.version_id === currentJob.current?.version_id)
      && (!selection.analysis_id || selection.analysis_id === currentJob.current?.analysis_id)) return;
    stop("Source context changed. Stale voice work was discarded.");
    audioCache.current.clear(); setPlan(null); setJob(null); currentJob.current = null;
    if (before.version !== selection.version_id || before.analysis !== selection.analysis_id) {
      history.current = []; setTranscript([]);
    }
  }, [signature, locationKey, selection.version_id, selection.analysis_id, stop]);

  useEffect(() => {
    alive.current = true;
    const cache = audioCache.current;
    const hidden = () => { if (document.visibilityState === "hidden") stop("Recording and playback stopped while the app is in the background."); };
    document.addEventListener("visibilitychange", hidden);
    return () => {
      alive.current = false; const token = invalidate();
      document.removeEventListener("visibilitychange", hidden);
      requests.current?.abort(); speechRequest.current?.abort(); recorder.current?.dispose();
      player.current?.dispose(); player.current = null; cache.clear();
      void cancelBackend(currentJob.current, token);
    };
  }, [project, cancelBackend, stop, invalidate]);

  async function playResponse(value: GuidePlan, token: number) {
    speechRequest.current?.abort();
    const controller = new AbortController(); speechRequest.current = controller;
    const valid = () => alive.current && sequence.current === token && !controller.signal.aborted;
    const clip = async (segment: GuideSegment) => {
      const key = `${value.run_id}/${segment.id}`;
      let audio = audioCache.current.get(key);
      if (!audio) {
        audio = await guideApi.audio(project, value, segment, controller.signal);
        if (!valid()) throw new DOMException("Superseded", "AbortError");
        audioCache.current.set(key, audio);
        while (audioCache.current.size > 4) audioCache.current.delete(audioCache.current.keys().next().value!);
      }
      return audio;
    };
    try {
      setError(""); setPhase("preparing"); setNotice("Preparing a verified spoken answer…");
      let next = value.segments[0] ? clip(value.segments[0]) : null;
      for (let index = 0; index < value.segments.length; index++) {
        const segment = value.segments[index]!;
        const audio = await next!;
        if (!valid()) return;
        // Revalidate even cached audio immediately before replay; a cue may never come from model-authored URLs.
        const cue = segment.cue ? await guideApi.cue(project, value, segment, controller.signal) : null;
        if (!segment.cue) await guideApi.plan(project, value.run_id, controller.signal);
        if (!valid()) return;
        const following = value.segments[index+1];
        next = following ? clip(following) : null;
        // Avoid an unhandled rejection when the next prefetch is aborted during current playback.
        void next?.catch(() => undefined);
        setSegmentId(segment.id); measure({ ttsMs: audio.generationMs });
        const ended = await playback().play(audio.blob, () => {
          if (!valid()) { player.current?.stop(); return; }
          setNotice(`Speaking part ${index+1} of ${value.segments.length}.`);
          if (index === 0 && askedAt.current) measure({ firstAudioMs: performance.now()-askedAt.current });
          const boundary = performance.now();
          window.dispatchEvent(new CustomEvent("buildsphere:guide-segment", { detail: {
            runId: value.run_id, segmentId: segment.id, boundary, position: player.current?.position,
          } }));
          if (cue && options.current.follow) {
            if (cue.project_id !== project || cue.version_id !== value.version_id || cue.analysis_id !== value.analysis_id
              || !cue.url.startsWith(`/projects/${project}/`)) return;
            const url = new URL(cue.url, location.origin);
            url.searchParams.set("guide_motion", options.current.motion ? "animate" : "reduce");
            expectedLocation.current = `${url.pathname}?${url.searchParams.toString()}`;
            router.push(`${url.pathname}?${url.searchParams.toString()}`, { scroll: false });
            measure({ cueMs: performance.now()-boundary });
            window.dispatchEvent(new CustomEvent("buildsphere:guide-navigation", { detail: { ...cue, boundary } }));
          }
        });
        if (ended === "stopped" || !valid()) return;
        if (next) { setPhase("preparing"); setNotice("Preparing the next verified part…"); }
      }
      if (valid()) { setPhase("ready"); setSegmentId(""); setNotice("Answer finished. Ask a follow-up or replay it."); }
    } catch (cause) {
      if (!valid()) return;
      player.current?.stop(); setPhase("unavailable");
      setError(messageOf(cause)); setNotice("Voice playback is unavailable. The verified text answer remains readable. Choose Replay when ready.");
    }
  }

  async function ask() {
    if (!context.data || question.trim().length < 4) return;
    stop(); const token = ++sequence.current;
    const controller = new AbortController(); requests.current = controller;
    askedAt.current = performance.now(); setMetrics({}); setError(""); setPlan(null);
    setPhase("thinking"); setNotice("Retrieving source and preparing a validated answer…");
    const asked = question.trim(), selected = context.data.selection;
    try {
      if (options.current.speak && context.data.speech.tts.available && typeof AudioContext !== "undefined") {
        try { await playback().prepare(); } catch { /* Text remains usable if browser audio is unavailable. */ }
      }
      // Do not abort submission before its ID returns: a superseded returned job is explicitly cancelled below.
      let value = await guideApi.ask(project, selected, asked, level, includeHistory ? history.current.slice(-3) : []);
      if (!alive.current || token !== sequence.current) { void cancelBackend(value, sequence.current); return; }
      currentJob.current = value; setJob(value);
      while (active(value)) {
        await wait(500);
        if (!alive.current || token !== sequence.current) return;
        value = await sharedIntelligence.job(project, value.id, controller.signal);
        if (!alive.current || token !== sequence.current) return;
        currentJob.current = value; setJob(value);
      }
      if (value.status !== "completed" || !value.result) throw new Error(value.error_message || `Response ${value.status}.`);
      const ready = await guideApi.plan(project, value.id, controller.signal);
      if (!alive.current || token !== sequence.current) return;
      setPlan(ready); setQuestion(""); history.current = [...history.current.filter(id => id !== value.id), value.id].slice(-3);
      setTranscript(previous => [...previous, { id: value.id, question: asked,
        answer: ready.result.claims.map(claim => claim.text).join(" "), path: selected.path }].slice(-12));
      measure({ answerMs: performance.now()-askedAt.current,
        firstTokenMs: value.cached ? null : value.result.generation_metrics?.time_to_first_token_ms ?? null });
      setPhase("ready"); setNotice(value.cached ? "Reused a compatible, source-verified answer." : "The source-verified answer is ready.");
      if (options.current.speak && context.data.speech.tts.available) await playResponse(ready, token);
    } catch (cause) {
      if (!alive.current || token !== sequence.current) return;
      setPhase("error"); setError(messageOf(cause)); setNotice("No unvalidated answer will be spoken. You can still inspect the source.");
    }
  }

  async function finishRecording() {
    const recording = recorder.current;
    if (!recording) return;
    const token = sequence.current;
    setPhase("transcribing"); setNotice("Transcribing locally. Review the recognized text before asking.");
    const controller = new AbortController(); requests.current = controller;
    try {
      const data = await recording.finish(); recorder.current = null;
      if (!alive.current || token !== sequence.current) return;
      const result = await guideApi.transcribe(project, data, controller.signal);
      if (!alive.current || token !== sequence.current) return;
      setQuestion(result.text); measure({ transcriptionMs: result.elapsed_ms });
      setPhase("ready"); setNotice("Recognized text is editable. Choose Ask guide to send it.");
    } catch (cause) {
      if (!alive.current || token !== sequence.current) return;
      recording.dispose(); recorder.current = null; setPhase("error");
      setError(cause instanceof DOMException && cause.name === "NotAllowedError" ? "Microphone permission was denied. Type your question or allow access in browser settings." : messageOf(cause));
    }
  }

  async function record() {
    stop(); const token = ++sequence.current;
    const recording = new MicrophoneTurn(); recorder.current = recording;
    setError(""); setPhase("requesting"); setNotice("Waiting for microphone permission…");
    try {
      await recording.start(signalStore.emit, () => { void finishRecording(); });
      if (!alive.current || token !== sequence.current) { recording.dispose(); return; }
      setPhase("listening"); setNotice("Listening. Finish recording when your question is complete; maximum 20 seconds.");
    } catch (cause) {
      if (!alive.current || token !== sequence.current) return;
      recording.dispose(); recorder.current = null; setPhase("error");
      setError(cause instanceof DOMException && cause.name === "NotAllowedError" ? "Microphone permission was denied. Type your question or allow access in browser settings." : messageOf(cause));
    }
  }

  const replay = () => {
    if (!plan) return;
    stop(); const token = ++sequence.current; askedAt.current = 0;
    void playResponse(plan, token);
  };
  const clear = () => { stop("Visible conversation cleared. Existing AI task/cache records follow project retention.");
    audioCache.current.clear(); history.current = []; setTranscript([]); setPlan(null); setJob(null); currentJob.current = null; setQuestion(""); };
  return { context, phase, question, setQuestion, level, setLevel, follow, setFollow, speak, setSpeak, motion, setMotion,
    muted, setMuted, notice, error, job, plan, transcript, includeHistory, setIncludeHistory, segmentId, metrics, signalStore,
    ask, record, finishRecording, stop, replay, clear,
    pause: () => player.current?.pause(), resume: async () => {
      try { await player.current?.resume(); } catch (cause) { setError(messageOf(cause)); }
    },
  };
}
