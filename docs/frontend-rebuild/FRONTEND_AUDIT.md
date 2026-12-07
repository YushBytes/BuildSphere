# BuildSphere frontend rebuild audit

Audit baseline: local `main` at `3eacfe7c89b823427d1519af472e43908130d375`, matching `origin/main`. The tracked frontend is the Next.js 16 App Router application in `web/`. Existing user files `tests/test_parser.py` and `web/AGENTS.md` are untracked and are preserved; the parser script is not run.

## Product and architecture

BuildSphere is a multi-tenant engineering workflow platform. The UI talks only to the same-origin Next route handler `/api/bs/[...path]`; `BUILDSPHERE_API_KEY` and upstream API URLs are server-side. Session/identity handling lives in server routes and `lib/server/identity.ts`. TanStack Query owns browser data state; Zod validates API responses; fetch-based SSE consumes Boom run events. Next security headers are configured in `next.config.ts`.

The initial audited route inventory was 31 pages; the rebuild adds `/projects/[projectId]/secrets`:

| Route | Capability |
|---|---|
| `/` | Dashboard and project/workspace summary |
| `/onboarding` | Development user onboarding |
| `/projects` | Workspace project list |
| `/projects/new` | Create a project |
| `/projects/[projectId]` | Project overview and settings |
| `/projects/[projectId]/activity` | Project audit activity |
| `/projects/[projectId]/intelligence` | Engineering Brief, artifacts, clarifications, exact snapshot approval, planning |
| `/projects/[projectId]/repository` | Public GitHub/archive imports and repository analysis |
| `/projects/[projectId]/xray` | Project Intelligence relationship graph |
| `/projects/[projectId]/workflows` | Boom run list |
| `/projects/[projectId]/workflows/[runId]` | Run tasks, attempts, events, SSE and controls |
| `/projects/[projectId]/agents` | Agent catalogue and project executions |
| `/projects/[projectId]/agents/[executionId]` | Agent actions and operation-bound approvals |
| `/projects/[projectId]/artifacts` | Artifact registry |
| `/projects/[projectId]/sandbox` | Workspace and execution list/actions |
| `/projects/[projectId]/sandbox/[jobId]` | Execution detail, logs, artifacts and approval |
| `/projects/[projectId]/quality` | Profiles and quality run history/start |
| `/projects/[projectId]/quality/[runId]` | Gate, plan approval, checks, findings, evidence/report |
| `/projects/[projectId]/recovery` | Recovery case list and create-from-quality |
| `/projects/[projectId]/recovery/[caseId]` | Diagnosis, proposal, exact-hash approval, verification, rollback |
| `/projects/[projectId]/delivery` | Provider capabilities, repositories and delivery cases |
| `/projects/[projectId]/delivery/[caseId]` | Changeset, review/approval and release flow |
| `/projects/[projectId]/releases` | Releases, provenance and approval |
| `/projects/[projectId]/deployments` | Environments, deployments, plans, health and rollback |
| `/projects/[projectId]/secrets` | Provider-aware write-only project secret lifecycle and metadata |
| `/projects/[projectId]/bench` | Bench suites, runs and metrics |
| `/projects/[projectId]/bench/[runId]` | Benchmark run outcomes and report |
| `/projects/[projectId]/bench/compare` | Run comparisons |
| `/activity` | Workspace audit activity |
| `/approvals` | Cross-subsystem approval inbox linking to decision pages |
| `/readiness` | Production readiness checks and evidence |
| `/settings` | User, workspace, members, budgets and preferences |

The existing frontend feature and API guides (`docs/frontend/API_INTEGRATION.md`, `FRONTEND_ARCHITECTURE.md`, `COMPONENT_SYSTEM.md`, `DEVELOPMENT_GUIDE.md`) describe the implementation. Main reusable code: `components/shell/*`, `components/ui/*`, `components/providers.tsx`, `components/audit/audit-table.tsx`, `components/delivery/*`, `components/intelligence/engineering-plan.tsx`, `components/xray/graph-canvas.tsx`, `lib/api/{client,endpoints,types,sse,bench}.ts`, `lib/hooks.ts`, `lib/status.ts`, and `lib/server/identity.ts`.

## Actions and API boundary

Create/update/archive projects; set workspace/user context; submit ideas and answers; start and poll brief/planning runs; approve/reject the exact snapshot hash; import public GitHub/archive sources; browse snapshots, reports and graph; start/cancel/resume workflows and consume SSE; approve agent operations by hash; request/approve/cancel sandbox work by spec hash; start quality runs and approve plans by hash; suppress findings with audited reasons; create recovery cases, request and decide exact proposal approvals, apply/rollback; register delivery configuration, approve changesets/releases/deployment plans by hashes, run health checks and rollback; run/cancel/compare Bench; read audit and readiness data. Forms use backend responses, query invalidation and explicit error/loading states. Sensitive decisions are mediated by confirmation dialogs.

Credential boundary: browser requests are same-origin and the API key is held by the server proxy. OIDC session cookies are `httpOnly`; user-selected development identity is not production authentication. Do not move credentials into local storage, client components, query strings, or public env variables.

## Verification results

- `npm run lint`: passed.
- `npm run typecheck`: passed.
- `npm test`: 75 tests passed across 6 files.
- `npm run build`: passed; Next.js generated all routes including project secrets.
- `npm run scan:bundle`: passed across 51 client assets; no server-only code, key values or credentials found.
- `npm run e2e`: 15 passed, 1 skipped (the mobile-only keyboard test is intentionally desktop-only). Playwright covered desktop and Pixel 7, including write-only secret storage. Screenshots are in `SCREENSHOTS.md`.
- `.venv312\\Scripts\\python.exe -m pytest -q tests/frontend_contract`: 5 skipped because fixture capture is opt-in. The capture mode was not enabled, so fixtures were not rewritten. `tests/test_parser.py` was not run.
- These checks use captured API fixtures; live external IdP/provider integrations are not implied. No billed LLM call was part of verification.

## Gaps and limitations to close or retain clearly

The app uses a custom SVG graph with real stats and bounded traversal controls. The rebuild adds project-scoped write-only secret lifecycle plus organization usage and budget editing. Some backend capabilities remain unpresented: a first-class project configuration area for repository and branch defaults, import cancellation, quality detail subreports/comparison/policy editing/reconciliation, recovery case creation and report/history, delivery policy/configuration/secret-ref lifecycle/revalidation/cancellation/history, and global OIDC session management. The feature/API matrix marks each as available or deferred; a backend endpoint existing does not mean its provider is configured or safe to expose as a general action.

The readiness/security docs remain authoritative: no real IdP, external secret store, live deployment provider or security assessment has been verified; private GitHub import is unavailable; sandbox networking is disabled; fake providers must be labelled; repair/delivery remain approval-bound. No UI work will claim otherwise.

## Git checkpoint and preservation

The pre-rebuild tracked frontend can be restored from commit `3eacfe7c89b823427d1519af472e43908130d375`. No tracked files were modified at audit start. The two untracked local files remain outside this audit's change set. `tests/test_parser.py` is neither executed nor edited.
