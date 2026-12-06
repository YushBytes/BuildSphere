import "server-only";

/**
 * Provider-neutral identity boundary (Phase 10, ADR-012; Phase 12, ADR-019).
 *
 * The only place the frontend decides how the caller is identified. Authorization is always decided by the backend.
 *
 * - `oidc` (production): the person signs in at the organization's OpenID Connect provider. The backend verifies the
 *   ID token and issues an opaque session token, which this server keeps in an httpOnly cookie (`bs_session`) and
 *   forwards as `Authorization: Bearer`. Page code never sees it; nothing is stored in localStorage/sessionStorage.
 * - `development`: an UNVERIFIED development identity chosen on the onboarding page (`X-User-Id`), clearly labelled.
 *   Refused in production builds unless explicitly overridden (and the backend refuses it in production regardless).
 * - `none`: no identity; user-scoped requests are refused.
 */

export type AuthMode = "development" | "oidc" | "none";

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
export const SESSION_COOKIE = "bs_session";
export const LOGIN_COOKIE = "bs_login";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const TOKEN = /^[A-Za-z0-9_-]{20,256}$/;

export function isProductionBuild(): boolean {
  return process.env.NODE_ENV === "production";
}

export function authMode(): { mode: AuthMode; productionOverride: boolean; reason: string | null } {
  const requested = (process.env.BUILDSPHERE_AUTH_MODE ?? "").trim().toLowerCase();
  const production = isProductionBuild();
  const allowDev = (process.env.BUILDSPHERE_ALLOW_DEV_IDENTITY ?? "").trim().toLowerCase() === "true";
  if (requested === "oidc") return { mode: "oidc", productionOverride: false, reason: null };
  const mode: AuthMode = requested === "none" ? "none" : requested === "development" ? "development" : production ? "none" : "development";
  if (mode === "development" && production && !allowDev) {
    return {
      mode: "none",
      productionOverride: false,
      reason: "This is a production build without a configured sign-in provider; the development identity is refused.",
    };
  }
  if (mode === "none") {
    return { mode, productionOverride: false, reason: "No sign-in provider is configured." };
  }
  return { mode, productionOverride: production, reason: null };
}

export function validUserId(value: string | undefined | null): string | null {
  const v = (value ?? "").trim().toLowerCase();
  return UUID.test(v) ? v : null;
}

export function validSessionToken(value: string | undefined | null): string | null {
  const v = (value ?? "").trim();
  return TOKEN.test(v) ? v : null;
}

/** Cookie attributes for authentication cookies: never readable by page code, Secure in production builds. */
export function authCookie(maxAgeSeconds: number, path = "/") {
  return { httpOnly: true, sameSite: "lax" as const, secure: isProductionBuild(), path, maxAge: Math.max(0, Math.floor(maxAgeSeconds)) };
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

/** Headers that identify the caller to the API, or null when there is no acceptable identity. */
export function upstreamIdentity(jar: { get(name: string): { value: string } | undefined }): Record<string, string> | null {
  const { mode } = authMode();
  if (mode === "oidc") {
    const token = validSessionToken(jar.get(SESSION_COOKIE)?.value);
    return token ? { Authorization: `Bearer ${token}` } : null;
  }
  const identity = resolveIdentity(jar.get(DEV_USER_COOKIE)?.value);
  return identity.userId ? { "X-User-Id": identity.userId } : null;
}

export async function apiCall(path: string, init: { method?: string; headers?: Record<string, string>; body?: unknown } = {}) {
  const base = process.env.BUILDSPHERE_API_URL;
  const key = process.env.BUILDSPHERE_API_KEY;
  if (!base || !key) return null;
  return fetch(`${base.replace(/\/$/, "")}/${path}`, {
    method: init.method ?? "GET",
    headers: { "X-API-Key": key, Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    body: init.body ? JSON.stringify(init.body) : undefined,
    cache: "no-store",
    redirect: "manual",
    signal: AbortSignal.timeout(15_000),
  });
}
