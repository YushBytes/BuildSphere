/**
 * One vocabulary for every backend state (Phase 10). States are shown with their real names; the tone only sets the
 * colour. The five quality gate outcomes are never collapsed into success/failure.
 */

export type Tone = "success" | "danger" | "warning" | "info" | "neutral" | "incomplete" | "accent";

const TONES: Record<string, Tone> = {};
const set = (tone: Tone, ...names: string[]) => names.forEach((n) => (TONES[n.toLowerCase()] = tone));

set("success", "pass", "passed", "succeeded", "success", "completed", "verified", "ready", "approved", "pushed", "artifact_ready",
  "deployed", "active", "accepted", "resolved", "healthy", "published", "rolled_back", "answered", "done", "valid", "eligible", "executed");
set("danger", "fail", "failed", "integrity_failed", "failed_verification", "rejected", "error", "unhealthy", "cancel_failed", "invalid", "timed_out", "prohibited", "high", "critical");
set("warning", "blocked", "needs_human_review", "awaiting_approval", "waiting_approval", "waiting", "partially_verified", "needs_review",
  "stale", "conflict", "open", "suppressed", "accepted_risk", "medium", "valid_with_warnings", "not_ready", "dismissed", "rolling_back");
set("info", "running", "queued", "pending", "planned", "created", "validating", "preparing", "repository_updated", "committed",
  "release_prepared", "building", "deploying", "verifying", "analyzing", "diagnosed", "proposal_ready", "applying", "applied", "in_progress",
  "claimed", "leased", "cancel_requested", "draft", "retrying", "low");
set("neutral", "cancelled", "not_applicable", "skipped", "revoked", "archived", "expired", "unknown", "none", "not_required");
set("incomplete", "incomplete", "incomplete_verification", "unavailable", "not_configured");

export function toneOf(status: string | null | undefined): Tone {
  if (!status) return "neutral";
  return TONES[status.toLowerCase()] ?? "neutral";
}

const LABELS: Record<string, string> = {
  NOT_APPLICABLE: "Not applicable",
  NEEDS_HUMAN_REVIEW: "Needs human review",
  AWAITING_APPROVAL: "Awaiting approval",
  PARTIALLY_VERIFIED: "Partially verified",
  FAILED_VERIFICATION: "Failed verification",
  INCOMPLETE_VERIFICATION: "Incomplete verification",
  REPOSITORY_UPDATED: "Repository updated",
  RELEASE_PREPARED: "Release prepared",
  ARTIFACT_READY: "Artifact ready",
  ROLLING_BACK: "Rolling back",
  ROLLED_BACK: "Rolled back",
  PROPOSAL_READY: "Proposal ready",
};

/** Human label; keeps gate outcomes (PASS/FAIL/BLOCKED/INCOMPLETE) verbatim because they are formal decisions. */
export function labelOf(status: string | null | undefined): string {
  if (!status) return "—";
  if (["PASS", "FAIL", "BLOCKED", "INCOMPLETE"].includes(status)) return status;
  if (LABELS[status]) return LABELS[status];
  const words = status.replace(/[_-]+/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const TERMINAL_RUN = new Set(["succeeded", "failed", "cancelled", "completed"]);

/** Whether a resource is still changing (used to poll at a sensible rate). */
export function isActive(status: string | null | undefined): boolean {
  const t = toneOf(status);
  return t === "info";
}

export const GATE_OUTCOMES = ["PASS", "FAIL", "BLOCKED", "INCOMPLETE", "NOT_APPLICABLE"] as const;

export const GATE_EXPLANATION: Record<string, string> = {
  PASS: "Every required check ran conclusively and no blocking finding remains.",
  FAIL: "At least one required check failed or a blocking finding was found.",
  BLOCKED: "Verification could not proceed (for example, an approval or prerequisite is missing).",
  INCOMPLETE: "Required evidence is missing; missing evidence never passes.",
  NOT_APPLICABLE: "No applicable checks for this input.",
};
