# Frontend architecture

## Stack

| Concern | Choice | Notes |
|---|---|---|
| Framework | Next.js 16.5 (App Router), React 19.3 | `output: "standalone"` |
| Language | TypeScript 5.9, `strict`, `noUncheckedIndexedAccess` | TS 6.1+ is not supported by eslint-config-next |
| Styling | Tailwind CSS 4.3 with semantic design tokens | `src/app/globals.css` |
| Data | TanStack Query 5 | cache, polling, background refresh |
| Validation | zod 4 (optional per request) | `request(..., { schema })` |
| Icons | lucide-react | one icon set |
| Tests | Vitest 5, Testing Library, jsdom; Playwright 1.65 | see the development guide |

There is no chart or graph library. The X-Ray graph is a small, deterministic SVG renderer (`src/components/xray/graph-canvas.tsx`, lazily loaded), and the few bars are plain CSS.

## Directory layout

```
web/
  src/app/
    layout.tsx                    root: theme bootstrap, skip link, providers
    globals.css                   design tokens (dark-first; light theme)
    onboarding/page.tsx           identity selection (development) / explanation (none)
    api/session/route.ts          identity status; set/clear the development identity cookie
    api/bs/[...path]/route.ts     allow-listed proxy to the BuildSphere API (adds key + identity)
    (app)/layout.tsx              application shell (sidebar, top bar, banners)
    (app)/page.tsx                dashboard
    (app)/projects/…              list, new, [projectId]/{overview, intelligence, repository, xray, workflows[/runId],
                                  agents[/executionId], sandbox[/jobId], quality[/runId], recovery[/caseId],
                                  delivery[/caseId], releases, deployments, artifacts, activity, secrets}
    (app)/approvals, activity, settings
    (app)/error.tsx, loading.tsx, not-found.tsx
  src/components/
    providers.tsx                 QueryClient, session, workspace, theme contexts
    shell/                        sidebar, top bar, breadcrumbs, banners, navigation model
    ui/                           design-system primitives (see COMPONENT_SYSTEM.md)
    delivery/, audit/, xray/      feature components shared by pages
  src/lib/
    api/client.ts                 the only HTTP client (errors, timeouts, cancellation, retries, validation)
    api/endpoints.ts              every endpoint the UI calls
    api/types.ts                  response types (from OpenAPI and captured responses)
    api/sse.ts                    Boom run event stream (fetch-based SSE reader)
    server/identity.ts            identity adapter (server only)
    hooks.ts                      projects, cross-project pending approvals
    status.ts, format.ts          state vocabulary, formatting
    intelligence.ts, delivery.ts, graph-layout.ts, storage.ts
  src/test/                       setup, utilities, fixtures (captured), integration tests
  e2e/                            Playwright end-to-end tests
```

## Data flow

1. Client components call functions from `lib/api/endpoints.ts` through TanStack Query.
2. `lib/api/client.ts` sends same-origin requests to `/api/bs/<path>`.
3. The proxy route checks the path against an allow-list (`health`, `platform/…`, `v1/…`) and resolves the identity through the adapter. It then adds `X-API-Key` and `X-User-Id` and forwards the request with a 30 s timeout (SSE is exempt). The response, including its error body, streams back unchanged.
4. Errors are normalised to `ApiError { status, code, detail, fieldErrors, kind }` and rendered by `QueryState`/`ErrorState`.

**Server and client split.** Layouts are server components; data pages are client components because every request needs the per-user proxy and interactive state. Route-level code splitting is automatic, and the X-Ray canvas is loaded with `next/dynamic`.

**Caching and polling.**
- Queries default to a 15 s `staleTime` with no refetch on focus.
- Pages poll only while something they show is active (for example a running run or a building release); otherwise they refresh every 30 s or not at all.
- After a mutation, only the affected queries are invalidated.
- Lists use the API's limit/offset paging where it exists, and browser paging for endpoints that return complete lists (audit logs, workspace projects).

**Real-time.** Workflow runs use the backend's existing SSE endpoint (`GET …/runs/{id}/events`), read with `fetch` so every Boom event name is handled. It resumes with `?after=<last seq>` and stops at `STREAM_END`. Everything else polls; no other real-time channel exists.

## Authorization model in the UI

- `useRole()` exposes the caller's workspace role (from `GET /platform/organizations`). It is used only to hide or disable actions that would certainly be refused, and pages explain the requirement.
- The backend is authoritative: it checks every request, and a 403 is shown as "Permission denied" with the backend's detail.
- Production environments, release approvals, change-set approvals, plan approvals, rollbacks and archiving are admin actions on the backend; the UI mirrors that.

## Error handling and states

Every data region goes through `QueryState`, which handles:
- loading (skeletons);
- error, mapped to network, timeout, unavailable, unauthenticated, forbidden, not found or server, with a retry offered only where it can help;
- empty, with an instruction for what to do next;
- stale (last good data kept, with a warning when a refresh fails).

Mutations show the backend's refusal inline. Dialogs stay open on failure. A route error boundary prevents blank pages, and `not-found.tsx` covers unknown routes.

## Accessibility and responsiveness

- **Markup:** semantic landmarks, a skip link, labelled navigation, breadcrumbs with `aria-current`, tables with captions and scoped headers.
- **Keyboard:** tabs follow the ARIA tab pattern with arrow keys; graph nodes are focusable buttons; dialogs are native modal `<dialog>` (focus trap, Escape).
- **Visuals:** visible focus rings; `prefers-reduced-motion` honoured; status is never conveyed by colour alone (each badge carries its state name).
- **Layout:** responsive from mobile (off-canvas navigation, columns hidden below breakpoints) to wide desktop (collapsible sidebar). The end-to-end suite runs on a desktop and a mobile (Pixel 7) profile.

## Security headers

`next.config.ts` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and a restrictive `Permissions-Policy`, and disables `X-Powered-By`.
