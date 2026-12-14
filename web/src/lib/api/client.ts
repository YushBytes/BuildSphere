/**
 * The single HTTP client for the BuildSphere API (Phase 10). Every request goes to this app's /api/bs proxy, which adds
 * the API key and the identity on the server. Responsibilities: base URL, timeouts, cancellation, error normalisation
 * (the backend uses `{detail}`, `{code, detail}` and FastAPI validation lists), safe retries (GET only, transient
 * statuses only) and optional runtime validation with zod.
 */
import type { ZodType } from "zod";

export const API_BASE = "/api/bs";
const DEFAULT_TIMEOUT_MS = 20_000;

export interface FieldError {
  field: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string;
  readonly fieldErrors: FieldError[];
  readonly extra: Record<string, unknown>;

  constructor(status: number, code: string, detail: string, fieldErrors: FieldError[] = [], extra: Record<string, unknown> = {}) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.fieldErrors = fieldErrors;
    this.extra = extra;
  }

  get kind(): "network" | "timeout" | "unauthenticated" | "forbidden" | "not_found" | "conflict" | "validation" | "unavailable" | "server" | "client" {
    if (this.status === 0) return this.code === "timeout" ? "timeout" : "network";
    if (this.status === 401) return "unauthenticated";
    if (this.status === 403) return "forbidden";
    if (this.status === 404) return "not_found";
    if (this.status === 409) return "conflict";
    if (this.status === 422) return "validation";
    if (this.status === 502 || this.status === 503 || this.status === 504) return "unavailable";
    if (this.status >= 500) return "server";
    return "client";
  }
}

const STATUS_CODES: Record<number, string> = {
  400: "bad_request",
  401: "unauthenticated",
  403: "forbidden",
  404: "not_found",
  409: "conflict",
  413: "payload_too_large",
  422: "validation_error",
  429: "rate_limited",
  500: "server_error",
  502: "bad_gateway",
  503: "unavailable",
  504: "timeout",
};

/** Normalises any backend error body. Never echoes request data. */
export function parseErrorBody(status: number, body: unknown): ApiError {
  const fallback = STATUS_CODES[status] ?? "error";
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (Array.isArray(b.detail)) {
      const fieldErrors = b.detail
        .filter((d): d is { loc?: unknown[]; msg?: string } => typeof d === "object" && d !== null)
        .map((d) => ({
          field: Array.isArray(d.loc) ? d.loc.filter((x) => x !== "body" && x !== "query").join(".") : "",
          message: String(d.msg ?? "Invalid value"),
        }));
      return new ApiError(status, "validation_error", fieldErrors.map((f) => (f.field ? `${f.field}: ${f.message}` : f.message)).join("; ") || "The request is invalid.", fieldErrors);
    }
    const { code, detail, ...extra } = b;
    const text = typeof detail === "string" ? detail : typeof b.message === "string" ? b.message : "";
    return new ApiError(status, typeof code === "string" ? code : fallback, text || defaultMessage(status), [], extra);
  }
  return new ApiError(status, fallback, defaultMessage(status));
}

function defaultMessage(status: number): string {
  if (status === 401) return "You are not signed in.";
  if (status === 403) return "You do not have permission to do this.";
  if (status === 404) return "Not found.";
  if (status >= 500) return "The server could not complete the request.";
  return "The request failed.";
}

export interface RequestOptions<T> {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  rawBody?: BodyInit;
  contentType?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
  schema?: ZodType<T>;
  accept?: "json" | "text" | "response";
  headers?: Record<string, string>;
  retries?: number;
  /** Small navigation metadata writes may finish after a document is left. */
  keepalive?: boolean;
}

const RETRYABLE = new Set([502, 503, 504]);

export async function request<T = unknown>(path: string, options: RequestOptions<T> = {}): Promise<T> {
  const method = options.method ?? "GET";
  const retries = method === "GET" ? (options.retries ?? 1) : 0;
  for (let attempt = 0; ; attempt++) {
    try {
      return await once(path, method, options);
    } catch (error) {
      const transient = error instanceof ApiError && (RETRYABLE.has(error.status) || error.kind === "network");
      if (!transient || attempt >= retries || options.signal?.aborted) throw error;
      await new Promise((resolve) => setTimeout(resolve, 400 * (attempt + 1)));
    }
  }
}

async function once<T>(path: string, method: string, options: RequestOptions<T>): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort("timeout"), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const onAbort = () => controller.abort("cancelled");
  options.signal?.addEventListener("abort", onAbort);
  const headers: Record<string, string> = { Accept: options.accept === "text" ? "text/plain, text/markdown, */*" : "application/json", ...options.headers };
  let body: BodyInit | undefined;
  if (options.rawBody !== undefined) {
    body = options.rawBody;
    if (options.contentType) headers["Content-Type"] = options.contentType;
  } else if (options.body !== undefined) {
    body = JSON.stringify(options.body);
    headers["Content-Type"] = "application/json";
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/${path.replace(/^\//, "")}`, { method, headers, body, signal: controller.signal, credentials: "same-origin", cache: "no-store", keepalive: options.keepalive });
  } catch {
    if (options.signal?.aborted) throw new ApiError(0, "cancelled", "The request was cancelled.");
    if (controller.signal.aborted) throw new ApiError(0, "timeout", "The request timed out.");
    throw new ApiError(0, "network_error", "The BuildSphere web server could not be reached.");
  } finally {
    clearTimeout(timeout);
    options.signal?.removeEventListener("abort", onAbort);
  }
  if (!response.ok) {
    const parsed = await response.json().catch(() => null);
    throw parseErrorBody(response.status, parsed);
  }
  if (response.status === 204) return undefined as T;
  if (options.accept === "response") return response as T;
  if (options.accept === "text") return (await response.text()) as T;
  const data: unknown = await response.json().catch(() => {
    throw new ApiError(response.status, "invalid_response", "The server returned an unreadable response.");
  });
  if (options.schema) {
    const result = options.schema.safeParse(data);
    if (!result.success) throw new ApiError(response.status, "invalid_response", "The server response did not have the expected shape.");
    return result.data;
  }
  return data as T;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export function query(params: Record<string, string | number | boolean | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** Items of either a page object or a plain list (the backend uses both). */
export function itemsOf<T>(value: Page<T> | T[] | { items: T[] } | null | undefined): T[] {
  if (!value) return [];
  return Array.isArray(value) ? value : value.items ?? [];
}
