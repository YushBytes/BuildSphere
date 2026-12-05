# Phase 10: User Experience Platform (completed, with deferred items)

**Goal:** a real, usable frontend for the Phase 0–9 backend that makes the engineering lifecycle understandable and controllable. Every important action uses the actual APIs and backend authorization, and the UI never pretends that an unsupported capability exists.

Design: [`user-experience-platform.md`](../architecture/user-experience-platform.md). Details:
- [`FRONTEND_ARCHITECTURE.md`](../frontend/FRONTEND_ARCHITECTURE.md);
- [`COMPONENT_SYSTEM.md`](../frontend/COMPONENT_SYSTEM.md);
- [`API_INTEGRATION.md`](../frontend/API_INTEGRATION.md);
- [`DEVELOPMENT_GUIDE.md`](../frontend/DEVELOPMENT_GUIDE.md).

## Starting point (verified)

`main` and `origin/main` were at `7506e92` (Phase 9, CI green). No frontend existed. The only frontend-related file was the JSON Schema contract in `packages/contracts`.

The API audit used the live OpenAPI schema (163 routes) plus responses captured from the real backend. That audit found one gap: there was no way to list a user's organizations.

## Delivered

| Area | Deliverable |
|---|---|
| Application | `web/`: Next.js 16.5 App Router, React 19.3, TypeScript 5.9 strict, Tailwind 4.3, TanStack Query 5, zod 4, lucide icons; standalone output |
| Security boundary | Server-side allow-listed proxy (`/api/bs/*`) holding the API key; provider-neutral identity adapter (`development` with an httpOnly cookie and banners; `none` by default in production builds; explicit override only); security headers |
| Design system | Semantic tokens (dark-first, consistent light theme), state vocabulary keeping all five gate outcomes and every recovery outcome distinct, accessible primitives |
| Shell | Collapsible sidebar (project sections disabled until a project is in context), breadcrumbs, workspace selector, theme toggle, account menu with role and identity status, development banner, skip link |
| Dashboard | Real counts (projects, running workflows, pending approvals, non-passing gates, open recovery), needs-attention list, next steps, project health, recent deliveries and deployments (fake labelled), recent activity, onboarding |
| Projects | List with search, status filter and archived toggle; creation (exact contract); overview with lifecycle, edit, admin archive |
| Intelligence | Eight-stage workflow (idea → Engineering Brief) with real states (generated, needs clarification, blocked, stale, ready for approval, approved, rejected); idea editor; clarifications (answer or dismiss with assumption); artifacts with origin and provenance labels; SRS markdown; validation and unresolved questions; hash-bound brief approval |
| Project Intelligence | GitHub and zip import, history, snapshot overview and languages, files (paged), dependencies, API and database, architecture (basis, cycles, unknowns), risk indicators (labelled static, not confirmed), generated documentation |
| Project X-Ray | Lazy SVG graph from the real graph endpoint (deterministic layout, filters, search, zoom and pan, focusable nodes), node details with every relationship and its evidence, accessible node and relationship tables |
| Workflows | Run list (status filter, paging), run detail (tasks, attempts, retry state, suspension, cancellation, failure), live SSE timeline, cancel and resume behind consequence dialogs |
| Agents | Catalog (permissions, limits), executions, step and tool-call history with inputs and results, validated output labelled as a model-generated proposal, usage and cost, tool-approval decisions bound to the operation hash |
| Sandbox | Executions and workspaces, command identity (digest image, argv, spec hash), runtime profile, network, limits, logs, artifacts, cleanup, approval (spec hash) and cancel |
| Quality | Gate explanations, run start, runs, gate decision and history, checks, findings with filters and evidence, plan approval (plan hash), report downloads, audited waivers that never override the gate |
| Recovery | Open from a quality run, verified observations vs AI hypotheses, root cause, proposal (exact diffs, risk, hash validity, application and verification plans), approval (proposal hash, high-risk acknowledgement), apply, verification and comparison, history, rollback |
| Delivery | Capability notice, repository connection (admin, provider options from capabilities, references never tokens), case start (with audited waiver path), why-blocked explanations, eligibility checks, change set (files, conflicts, problems, diffs, commit message) and approval, releases, deployments, approvals, history, report |
| Releases and deployments | Release history, provenance, artifact download, release approval (artifact hash); environment and target registration (admin, fake provider labelled), deployment requests, plan approval (plan hash), health with INCOMPLETE handling, re-check, rollback with limitations |
| Approval Center | Pending items from eight sources with exact hashes and requirements; review links to the owning page; never approves itself |
| Activity | Workspace and project audit history, filterable, read-only; sensitive keys never shown |
| Settings | Account and identity mode, workspace and members, create workspace, budgets, delivery and quality capabilities, effective delivery policy, repository connections, appearance; notifications shown as unavailable |
| States | Loading skeletons, empty instructions, unavailable, permission denied, validation, network, timeout, server, stale data, background execution, success and failure feedback; route error boundary; 404 |
| Backend | `GET /platform/organizations` (caller's memberships only) with a test; opt-in contract fixture capture (`tests/frontend_contract`, 117 fixtures) |
| CI | New `frontend` job: lint, type check, tests, production build, `npm audit`, Playwright end-to-end |

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Consistent design system | ✅ | `globals.css` tokens, `components/ui`, `COMPONENT_SYSTEM.md` |
| Navigation and shell work | ✅ | `shell.test.tsx`, end-to-end navigation (desktop and mobile) |
| Dashboard uses real data | ✅ | Real API smoke (local), end-to-end dashboard |
| Project management works | ✅ | Integration: list, search, create (exact body), backend error; end-to-end create |
| Intelligence connects to real APIs | ✅ | Integration: stages, provenance, approval with the exact snapshot hash; end-to-end brief start |
| Project Intelligence inspectable | ✅ | Integration and end-to-end |
| X-Ray visualizes real graph data | ✅ | Layout unit tests on the captured graph; end-to-end graph and table |
| Workflow monitoring works | ✅ | Integration: tasks and SSE timeline; end-to-end |
| Agent activity visible | ✅ | Agent pages (fixture shapes from a real Release Analyst execution) |
| Sandbox jobs inspectable | ✅ | Sandbox pages; approval bound to the spec hash |
| Quality reports usable | ✅ | Integration and end-to-end |
| Recovery proposals and approvals work | ✅ | Integration: approval with the exact proposal hash; end-to-end proposal review |
| Delivery and release interfaces work | ✅ | Integration: change-set approval and blocking reasons; end-to-end |
| Deployment capabilities honestly represented | ✅ | Integration and end-to-end ("No live deployment provider", "fake · not live") |
| Approval Center works with backend authorization | ✅ | Integration: four systems, links only; decisions use the owning endpoints |
| Activity uses real data | ✅ | Audit pages; component test |
| Settings reflect actual capabilities | ✅ | Settings page (capabilities, policy, budgets; unavailable items stated) |
| Development authentication limits communicated | ✅ | Banners, onboarding, identity adapter tests |
| Empty, loading, error states complete | ✅ | `QueryState` tests; error boundary |
| Responsive and accessible behaviour tested | ✅ | End-to-end mobile profile, keyboard skip link, ARIA tabs test |
| Production build succeeds | ✅ | Local build; CI `frontend` job |
| Tests pass | ✅ | Below |
| Documentation complete | ✅ | Six documents plus README and status updates |
| Final commit pushed, CI green on the exact SHA | ✅ | [Run 47542403442](https://github.com/YushBytes/BuildSphere/actions/runs/47542403442) on `c690546`, all jobs green |

## Test evidence (local, Windows)

| Check | Result |
|---|---|
| Vitest (unit, component, integration) | 62 passed (6 files) |
| Playwright end-to-end (production build, Chromium desktop + Pixel 7) | 13 passed, 1 skipped (the keyboard check runs on desktop only) |
| ESLint | 0 problems |
| TypeScript strict | 0 errors |
| Production build | Succeeded: 32 routes |
| `npm audit` | 0 vulnerabilities |
| Real backend smoke through the proxy (local API, fake LLM, runtime and providers) | Identity required without a user; open-proxy guard; user, workspace and project creation; validation errors passed through; httpOnly identity cookie; all main pages 200; security headers present |
| Backend | `tests/platform/test_platform_api.py` 24 passed; capture module skips by default; ruff baseline and strict, format, mypy (152 files) pass |

## CI evidence

Run [47542403442](https://github.com/YushBytes/BuildSphere/actions/runs/47542403442) on `c690546` (head of the Phase 10 commits): **all five jobs green**.

| Job | Result |
|---|---|
| Frontend (new) | ESLint and strict type check pass; Vitest 62 passed (6 files); production build succeeded; npm audit 0 vulnerabilities; Playwright end-to-end 13 passed / 1 skipped (Chromium desktop + Pixel 7) |
| Backend tests, PostgreSQL 16 | 914 passed, 20 skipped (Alembic round trip clean) |
| Backend tests, SQLite | 909 passed, 22 skipped |
| Lint, types, dependency audit | ruff baseline + strict, format, mypy pass; pip-audit: no known vulnerabilities |
| Real runtime (gVisor `release-20261130.0`) | sandbox, quality, recovery and delivery real-runtime tests pass |
| Docker + compose | image build and all six compose smokes PASS |

## Deferred and limitations

- No authentication provider (ADR-012): development identity only, and a production build needs the explicit override.
- No notifications, member invitations or role management: no backend endpoints.
- No live deployment provider or secret vault: the UI states this (Phase 9).
- No project-wide pending-agent-approval endpoint: the Approval Center finds waiting executions instead.
- Cross-project views are bounded (12 projects for approvals, 6 for health) to limit request fan-out.
- No policy editors: delivery, quality and recovery policies are shown read-only and changed through the API.
- The X-Ray graph is capped at the first 2,000 nodes returned by the API; truncation is shown.
- The dashboard has no historical trend charts: no backend time series exists, and decorative charts were deliberately not built.
