import type { DeliveryCase } from "./api/types";

/** Why a delivery cannot proceed, in plain words, from the backend's recorded eligibility and failure. */
export function blockingReasons(c: DeliveryCase): string[] {
  const reasons = (c.eligibility.problems ?? []).map((p) => `${p.message} (${p.code})`);
  if (c.failure_code && !reasons.some((r) => r.includes(c.failure_code as string))) reasons.push(`${c.failure_message ?? c.failure_code} (${c.failure_code})`);
  return reasons;
}
