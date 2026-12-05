# User Experience Platform (Phase 10)

The BuildSphere web application (`web/`) is the user-facing product for the Phase 0–9 backend. It makes the engineering lifecycle visible and controllable: what exists, what is running, what needs a decision and what has been delivered. It never pretends that an unavailable capability exists.

Details:
- [`FRONTEND_ARCHITECTURE.md`](../frontend/FRONTEND_ARCHITECTURE.md): structure and data flow;
- [`COMPONENT_SYSTEM.md`](../frontend/COMPONENT_SYSTEM.md): design system;
- [`API_INTEGRATION.md`](../frontend/API_INTEGRATION.md): every endpoint used;
- [`DEVELOPMENT_GUIDE.md`](../frontend/DEVELOPMENT_GUIDE.md): setup, testing, build.

```
Browser ──(same origin only)──► Next.js server (web/)
  React UI, TanStack Query          /api/session   identity status; development identity cookie (httpOnly)
  no API key, no identity header    /api/bs/<path> allow-listed proxy: adds X-API-Key + X-User-Id
                                                      │
                                                      ▼
                                            BuildSphere API (FastAPI)  ── authoritative for every permission
```

## Principles

- **Real data only.** Every number, list and state comes from the backend. When an endpoint does not exist (for example notifications, member invitations, or listing pending agent approvals across executions), the UI either says so or derives the view from endpoints that do exist, and documents how.
- **The backend decides.** Roles shown in the UI are hints. Every permission check, validation, gate and eligibility decision is made by the API, and its errors are shown as returned.
- **Exact approvals.** Every approval dialog shows what will happen (diff, plan, specification, command) and the exact hash it binds to. It requires an explicit confirmation and waits for the backend's answer. Nothing is marked approved locally.
- **Honest integrations.** The capabilities route drives what the Delivery pages offer. Fake repository and deployment providers are labelled "fake · not live" wherever they appear. The UI states that no live deployment provider and no secret vault exist.
- **No hidden reasoning.** Agent pages show user-facing execution evidence (actions, tool inputs and results, validated output, usage), never prompts or model reasoning. Model output is labelled as a proposal, and agents never appear to have approval authority.

## Identity and security boundary

There is no authentication provider (ADR-012). The provider-neutral identity adapter (`web/src/lib/server/identity.ts`) is the single decision point.

| Mode | When | Behaviour |
|---|---|---|
| `development` | Default outside production builds | The user id comes from an httpOnly, SameSite=Strict cookie chosen on `/onboarding` (or `BUILDSPHERE_DEV_USER_ID`). A permanent banner says it is an unverified development stub |
| `none` | Default in production builds | No identity; the API proxy refuses user-scoped calls and onboarding explains why |
| development in a production build | Only with `BUILDSPHERE_ALLOW_DEV_IDENTITY=true` | Works, with a red banner; never a silent fallback |

The service API key exists only in the server environment. The browser stores nothing secret; localStorage holds only UI preferences (theme, sidebar, selected workspace, last project). A future authentication provider is added as a new mode in the adapter; pages do not change.

## Backend change (narrowly scoped)

The backend had no way to discover a user's workspaces: there was a route to create an organization and to get one by id, but none to list them. Phase 10 adds `GET /platform/organizations`, which returns only the caller's own memberships (organization and role). It is tested in `tests/platform/test_platform_api.py`. No other backend behaviour changed.

## Contract fixtures

`tests/frontend_contract` (opt-in: `BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1`) drives real backend flows (fake LLM, fake sandbox runtime and fake delivery providers; no network, no keys) and saves 117 JSON responses to `web/src/test/fixtures/api/`. Frontend unit, integration and end-to-end tests use these, so the UI is tested against shapes the backend actually returns. Re-run the capture after any API change.

## Unsupported or limited (stated in the UI)

- Authentication: development identity only. A production build is unusable without the explicit override.
- Notifications and member invitations: no backend.
- Live deployments, a secret vault and private repositories: not integrated (Phase 9 limits).
- Pending agent tool approvals come from the read-only `GET /v1/projects/{id}/agent-approvals?status=pending` (Phase 11); decisions stay on the execution page.
- Cross-project views (dashboard, approvals) cover at most the 12 most recent active projects (health covers 6), to bound the request fan-out.
- Audit logs are returned as complete lists by the API and are paged in the browser.
- Delivery policies, budgets, quality policies and suppressions are shown read-only or with the existing mutation endpoints. There is no policy editor UI; policy changes use the API.
