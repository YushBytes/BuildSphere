/** Engineering Brief stages and their state, derived only from what the backend reports (Phase 10). */
import type { IntelligenceOverview, Json } from "./api/types";

export const STAGES = [
  { id: "idea", label: "Idea" },
  { id: "requirements", label: "Requirements" },
  { id: "clarifications", label: "Clarifications" },
  { id: "srs", label: "SRS" },
  { id: "feasibility", label: "Feasibility" },
  { id: "technology", label: "Technology" },
  { id: "architecture", label: "Architecture" },
  { id: "brief", label: "Engineering Brief" },
] as const;
export type StageId = (typeof STAGES)[number]["id"];

/** The state of one stage, derived only from what the backend reports. */
export function stageState(stage: StageId, overview: IntelligenceOverview | undefined): { status: string; label: string } {
  if (!overview) return { status: "unknown", label: "…" };
  if (stage === "idea") return overview.idea_revision ? { status: "completed", label: `Revision ${overview.idea_revision}` } : { status: "pending", label: "Not submitted" };
  if (stage === "clarifications") {
    const c = overview.clarifications;
    if (c.open_blocking > 0) return { status: "blocked", label: `${c.open_blocking} blocking open` };
    if (c.open > 0) return { status: "needs_review", label: `${c.open} open` };
    return c.answered + c.dismissed > 0 ? { status: "completed", label: "Resolved" } : { status: "pending", label: "None yet" };
  }
  const key = stage === "brief" ? "specification" : stage;
  const a = overview.artifacts[key] as (Json & { version?: number; stale?: boolean; decision?: string | null; ready_for_planning?: boolean }) | null | undefined;
  if (!a) return { status: "pending", label: "Not generated" };
  if (a.stale) return { status: "stale", label: `v${a.version} · stale` };
  if (stage === "brief") {
    if (a.decision === "approved") return { status: "approved", label: `v${a.version} · approved` };
    if (a.decision === "rejected") return { status: "rejected", label: `v${a.version} · rejected` };
    return a.ready_for_planning ? { status: "awaiting_approval", label: `v${a.version} · ready for approval` } : { status: "not_ready", label: `v${a.version} · not ready` };
  }
  return { status: "succeeded", label: `v${a.version} · generated` };
}
