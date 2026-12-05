import "server-only";

/**
 * Provider-neutral identity boundary (Phase 10, ADR-012).
 *
 * BuildSphere has no managed authentication provider yet. The backend accepts an UNVERIFIED development identity
 * (`X-User-Id`) behind a service API key. This adapter is the only place the frontend decides who the caller is:
 *
 * - `development`: the user id comes from an httpOnly cookie chosen on the onboarding page (or a configured default).
 *   It is clearly labelled as a development identity everywhere in the UI.
 * - `none`: no identity; user-scoped requests are refused.
 *
 * A production build never falls back silently: the development identity is refused there unless the operator sets
 * BUILDSPHERE_ALLOW_DEV_IDENTITY=true, and the UI then shows a red warning. A real provider would be added here as a
 * new mode; nothing else in the app needs to change. Authorization is always decided by the backend.
 */

export type AuthMode = "development" | "none";

export interface IdentityStatus {
  mode: AuthMode;
  /** True when the identity is the unverified development stub (always true in development mode). */
  development: boolean;
  /** True when a production build was explicitly allowed to use the development identity. */
  productionOverride: boolean;
  userId: string | null;
  apiConfigured: boolean;
  reason: string | null;
}

export const DEV_USER_COOKIE = "bs_dev_user";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export function isProductionBuild(): boolean {
  return process.env.NODE_ENV === "production";
}

export function authMode(): { mode: AuthMode; productionOverride: boolean; reason: string | null } {
  const requested = (process.env.BUILDSPHERE_AUTH_MODE ?? "").trim().toLowerCase();
  const production = isProductionBuild();
  const allowDev = (process.env.BUILDSPHERE_ALLOW_DEV_IDENTITY ?? "").trim().toLowerCase() === "true";
  const mode: AuthMode = requested === "none" ? "none" : requested === "development" ? "development" : production ? "none" : "development";
  if (mode === "development" && production && !allowDev) {
    return {
      mode: "none",
      productionOverride: false,
      reason: "This is a production build and no authentication provider is configured; the development identity is refused.",
    };
  }
  if (mode === "none") {
    return { mode, productionOverride: false, reason: "No authentication provider is configured." };
  }
  return { mode, productionOverride: production, reason: null };
}

export function validUserId(value: string | undefined | null): string | null {
  const v = (value ?? "").trim().toLowerCase();
  return UUID.test(v) ? v : null;
}

export function resolveIdentity(cookieValue: string | undefined): IdentityStatus {
  const { mode, productionOverride, reason } = authMode();
  const apiConfigured = Boolean(process.env.BUILDSPHERE_API_URL && process.env.BUILDSPHERE_API_KEY);
  if (mode !== "development") {
    return { mode, development: false, productionOverride, userId: null, apiConfigured, reason };
  }
  const userId = validUserId(cookieValue) ?? validUserId(process.env.BUILDSPHERE_DEV_USER_ID);
  return { mode, development: true, productionOverride, userId, apiConfigured, reason: userId ? null : "No development identity selected." };
}
