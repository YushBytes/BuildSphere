"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { ApiError } from "@/lib/api/client";
import { platform } from "@/lib/api/endpoints";
import type { Membership } from "@/lib/api/types";
import { usePreference } from "@/lib/storage";

/** Identity status as reported by the server-side identity adapter (/api/session). Never contains a secret. */
export interface Session {
  mode: "development" | "oidc" | "none";
  development: boolean;
  productionOverride: boolean;
  userId: string | null;
  apiConfigured: boolean;
  reason: string | null;
}

/** Raised when the API says the identity is missing or invalid (expired cookie, deleted user, changed server). */
export const IDENTITY_INVALID_EVENT = "bs-identity-invalid";

function signalIdentity(error: unknown) {
  if (error instanceof ApiError && error.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new Event(IDENTITY_INVALID_EVENT));
  }
}

function makeClient() {
  return new QueryClient({
    queryCache: new QueryCache({ onError: signalIdentity }),
    mutationCache: new MutationCache({ onError: signalIdentity }),
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        // Retries are done by the API client for transient failures only; never retry 4xx here.
        retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 1,
      },
      mutations: { retry: false },
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeClient);
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <SessionProvider>
          <WorkspaceProvider>{children}</WorkspaceProvider>
        </SessionProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

// ── Session ─────────────────────────────────────────────────────────────────

interface SessionValue {
  session: Session | undefined;
  loading: boolean;
  selectUser: (userId: string) => Promise<void>;
  clearUser: () => Promise<void>;
}
const SessionContext = createContext<SessionValue | null>(null);

async function sessionCall(method: "GET" | "POST" | "DELETE", body?: unknown): Promise<Session> {
  const response = await fetch("/api/session", {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  const data = (await response.json()) as Session & { code?: string; detail?: string };
  if (!response.ok) throw new ApiError(response.status, data.code ?? "error", data.detail ?? "The session request failed.");
  return data;
}

function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["session"], queryFn: () => sessionCall("GET"), staleTime: Infinity });
  // Switching identity drops every cached response of the previous identity but keeps the session query itself:
  // clearing it would detach the long-lived observer above, which would keep showing the old identity (Phase 11 fix).
  const switchTo = useCallback((s: Session) => {
    const others = { predicate: (q: { queryKey: readonly unknown[] }) => q.queryKey[0] !== "session" };
    void client.cancelQueries(others);
    client.removeQueries(others);
    client.getMutationCache().clear();
    client.setQueryData(["session"], s);
  }, [client]);
  const selectUser = useCallback(async (userId: string) => switchTo(await sessionCall("POST", { userId })), [switchTo]);
  const clearUser = useCallback(async () => switchTo(await sessionCall("DELETE")), [switchTo]);
  const value = useMemo(() => ({ session: query.data, loading: query.isPending, selectUser, clearUser }), [query.data, query.isPending, selectUser, clearUser]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const v = useContext(SessionContext);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

// ── Workspace (organization) ────────────────────────────────────────────────

interface WorkspaceValue {
  memberships: Membership[];
  current: Membership | null;
  setCurrent: (orgId: string) => void;
  loading: boolean;
  error: unknown;
  refetch: () => void;
}
const WorkspaceContext = createContext<WorkspaceValue | null>(null);
const WORKSPACE_KEY = "bs.workspace"; // a UI preference (an organization id), not a credential

function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { session } = useSession();
  const enabled = Boolean(session?.userId);
  const query = useQuery({ queryKey: ["organizations"], queryFn: ({ signal }) => platform.organizations(signal), enabled });
  const [selected, setSelected] = usePreference(WORKSPACE_KEY);
  const memberships = useMemo(() => query.data ?? [], [query.data]);
  const current = memberships.find((m) => m.organization.id === selected) ?? memberships[0] ?? null;
  const setCurrent = useCallback((orgId: string) => setSelected(orgId), [setSelected]);
  const value = useMemo(
    () => ({ memberships, current, setCurrent, loading: enabled && query.isPending, error: query.error, refetch: () => void query.refetch() }),
    [memberships, current, setCurrent, enabled, query],
  );
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceValue {
  const v = useContext(WorkspaceContext);
  if (!v) throw new Error("useWorkspace outside WorkspaceProvider");
  return v;
}

/** The current user's role in the current workspace (display only; the backend decides every permission). */
export function useRole(): { role: string | null; isAdmin: boolean } {
  const { current } = useWorkspace();
  const role = current?.role ?? null;
  return { role, isAdmin: role === "owner" || role === "admin" };
}

// ── Theme ───────────────────────────────────────────────────────────────────

type Theme = "dark" | "light";
const ThemeContext = createContext<{ theme: Theme; setTheme: (t: Theme) => void }>({ theme: "dark", setTheme: () => undefined });

function ThemeProvider({ children }: { children: ReactNode }) {
  const [stored, store] = usePreference("bs.theme");
  const theme: Theme = stored === "light" ? "light" : "dark";
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const setTheme = useCallback((t: Theme) => store(t), [store]);
  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}
