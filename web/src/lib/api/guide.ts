import { ApiError, request } from "./client";
import type { CodeNavigationContext } from "./code";
import type { Job } from "./shared-intelligence";

export interface GuideSelection {
  version_id?: string | null;
  analysis_id?: string | null;
  node_id?: string | null;
  path?: string | null;
  start_line?: number | null;
  end_line?: number | null;
  page: string;
  mode?: "product" | "journey" | "architecture";
  relationship_id?: string | null;
  topic_id?: string | null;
  step_id?: string | null;
  finding_id?: string | null;
  explanation_id?: string | null;
}
export interface ResolvedGuideSelection extends GuideSelection {
  project_id: string;
  version_id: string;
  analysis_id: string;
  node_id: string;
  path: string;
  node_name: string;
  node_kind: string;
}
export interface SpeechCapabilities {
  stt: { available: boolean; reason: string | null };
  tts: { available: boolean; reason: string | null };
  language: string;
  voice: string;
  max_recording_seconds: number;
  raw_audio_retained: boolean;
  turn_boundary: string;
  native_speech_preemption: boolean;
}
export interface GuideContext {
  selection: ResolvedGuideSelection;
  speech: SpeechCapabilities;
}
export interface GuideCue {
  id: string;
  type: "focus_entity" | "open_source" | "highlight_relationship" | "select_topic" | "walkthrough_step";
  url: string;
  project_id: string;
  version_id: string;
  analysis_id: string;
  path: string;
  node_id: string;
  start_line: number;
  end_line: number;
  topic_id?: string;
  step_id?: string;
}
export interface GuideSegment {
  id: string;
  kind: "claim" | "reference_glossary" | "reading_action" | "status";
  origin?: "structured_reading_target" | "ai_interpretation";
  text: string;
  evidence_ids: string[];
  cue: GuideCue | null;
}
export interface GuidePlan {
  run_id: string;
  version_id: string;
  analysis_id: string;
  segments: GuideSegment[];
  result: NonNullable<Job["result"]>;
  synchronization: "validated-segment-boundary";
}

export function fromCodeContext(context: CodeNavigationContext, page = "code"): GuideSelection {
  return {
    version_id: context.versionId, analysis_id: context.analysisId, path: context.path,
    node_id: context.symbolId, start_line: context.range?.start, end_line: context.range?.end,
    explanation_id: context.explanationId, step_id: context.walkthroughStepId, page,
  };
}

export function selectionOnly(context: GuideSelection): GuideSelection {
  const { version_id, analysis_id, node_id, path, start_line, end_line, page, mode,
    relationship_id, topic_id, step_id, finding_id, explanation_id } = context;
  return { version_id, analysis_id, node_id, path, start_line, end_line, page, mode,
    relationship_id, topic_id, step_id, finding_id, explanation_id };
}

export const guideSignature = (selection: GuideSelection) => JSON.stringify(selectionOnly(selection));
const root = (project: string) => `/v1/projects/${encodeURIComponent(project)}/copilot/guide`;
const segmentBody = (plan: GuidePlan, segment: GuideSegment) => ({
  run_id: plan.run_id, segment_id: segment.id, version_id: plan.version_id, analysis_id: plan.analysis_id,
});

export const guideApi = {
  context: (project: string, selection: GuideSelection, signal?: AbortSignal) =>
    request<GuideContext>(`${root(project)}/context`, { method: "POST", body: selectionOnly(selection), signal }),
  ask: (project: string, selection: GuideSelection, question: string, level: string, conversationIds: string[], signal?: AbortSignal) =>
    request<Job>(`${root(project)}/turns`, { method: "POST", signal,
      body: { selection: selectionOnly(selection), question, level, conversation_ids: conversationIds } }),
  plan: (project: string, id: string, signal?: AbortSignal) =>
    request<GuidePlan>(`${root(project)}/turns/${id}/segments`, { signal }),
  transcribe: (project: string, data: Blob, signal: AbortSignal) =>
    request<{ text: string; elapsed_ms: number; audio_ms: number; model: string }>(`${root(project)}/transcribe`, {
      method: "POST", rawBody: data, contentType: "audio/wav", timeoutMs: 60_000, signal,
    }),
  audio: async (project: string, plan: GuidePlan, segment: GuideSegment, signal: AbortSignal) => {
    const backoff = [250, 500, 1000, 1500, 2000, 2500];
    let response: Response;
    for (let attempt = 0; ; attempt++) {
      try {
        response = await request<Response>(`${root(project)}/speech`, {
          method: "POST", body: segmentBody(plan, segment), accept: "response", timeoutMs: 60_000, signal,
        });
        break;
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 429 || error.code !== "local_speech_busy" || attempt >= backoff.length) throw error;
        await new Promise<void>((resolve, reject) => {
          if (signal.aborted) { reject(new DOMException("Superseded", "AbortError")); return; }
          const abort = () => { clearTimeout(timer); signal.removeEventListener("abort", abort); reject(new DOMException("Superseded", "AbortError")); };
          const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, backoff[attempt]);
          signal.addEventListener("abort", abort, {once:true});
        });
      }
    }
    if (!response.headers.get("content-type")?.startsWith("audio/wav")) throw new Error("Local speech returned unsupported audio.");
    const blob = await response.blob();
    if (blob.size > 2_200_000) throw new Error("Local speech exceeded its playback budget.");
    const measured = (name: string) => {
      const value = response.headers.get(name), number = Number(value);
      return value !== null && Number.isFinite(number) && number >= 0 ? number : null;
    };
    return { blob, generationMs: measured("x-speech-generation-ms"), durationMs: measured("x-audio-duration-ms") };
  },
  cue: (project: string, plan: GuidePlan, segment: GuideSegment, signal: AbortSignal) =>
    request<GuideCue>(`${root(project)}/navigation`, { method: "POST", signal,
      body: { ...segmentBody(plan, segment), cue_id: segment.cue?.id } }),
};
