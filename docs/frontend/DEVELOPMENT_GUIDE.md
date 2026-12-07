# Frontend development guide

## Prerequisites

- Node.js 20.9 or later (CI uses 24) and npm. The lockfile is `web/package-lock.json`; install with `npm ci`.
- A running BuildSphere API for interactive use (see the root README).

## Configuration

Copy `web/.env.example` to `web/.env.local`. Every variable is read on the server only.

| Variable | Purpose |
|---|---|
| `BUILDSPHERE_API_URL` | Base URL of the API, e.g. `http://127.0.0.1:8000` |
| `BUILDSPHERE_API_KEY` | The API's service key (`API_KEY` on the backend). Never sent to the browser |
| `BUILDSPHERE_AUTH_MODE` | `development`, `oidc`, or `none`; production build refuses development identity by default |
| `BUILDSPHERE_DEV_USER_ID` | Optional default development user |
| `BUILDSPHERE_ALLOW_DEV_IDENTITY` | `true` lets a production build use the development identity (red banner) |

Never commit `.env*` files (they are git-ignored). Do not put credentials in URLs or browser storage.

## Run

```bash
cd web
npm ci
npm run dev                      # http://localhost:3000; CORS is irrelevant because the browser only calls this app
```

On first visit `/onboarding` creates or selects a BuildSphere user (development identity). Then create a workspace in Settings if you have none.

**A local backend for development** (fake LLM, fake sandbox runtime and fake delivery providers; no keys):

```bash
ENVIRONMENT=development DATABASE_URL=sqlite:///./dev.db API_KEY=dev-key LLM_PROVIDER=fake GEMINI_API_KEY= \
SANDBOX_BACKEND=fake DELIVERY_FAKE_PROVIDERS=true LLM_BUDGET_POLICY=unrestricted alembic upgrade head
# same environment:
uvicorn api:app --port 8000
```

## Quality gates (all run in CI, job `frontend`)

```bash
npm run lint          # ESLint 9 with eslint-config-next (core-web-vitals + TypeScript)
npm run typecheck     # tsc --noEmit, strict
npm test              # Vitest: unit, component and page integration tests
npm run build         # production build
npm audit --audit-level=high
npx playwright install chromium && npm run e2e   # end-to-end on the production build (desktop + mobile)
```

## Tests

| Layer | Where | What |
|---|---|---|
| Unit | `src/lib/**/*.test.ts` | API client (errors, retries, timeout, cancellation, validation), status vocabulary, formatting, stage derivation, X-Ray layout, SSE parsing, blocking reasons, identity adapter, proxy and session routes |
| Component | `src/components/components.test.tsx` | Status badges, confirmation dialog (disabled until confirmed; shows backend refusal; closes only on success), query states, tables, tabs, diffs, audit filtering |
| Integration | `src/test/integration/*.test.tsx` | Real pages with real providers and API client; the API is answered with captured responses. Covers project creation, Intelligence approval (exact hash), Project Intelligence, workflow events, Quality, Recovery approval (exact hash), Delivery approval and blocking reasons, deployment capabilities, Approval Center, shell |
| End-to-end | `e2e/app.spec.ts` | The production build in Chromium (desktop and Pixel 7): navigation, project creation, Intelligence, Project Intelligence, X-Ray, write-only secret storage, workflow status, Quality report, Recovery proposal, Delivery review, deployment capabilities, keyboard skip link. Major route captures are saved in `docs/frontend-rebuild/screenshots/`. |

No test calls a live backend, LLM or cloud provider.

**Fixtures.** `src/test/fixtures/api/*.json` are captured from the real backend by `tests/frontend_contract`. Regenerate them after changing an API:

```bash
BUILDSPHERE_CAPTURE_FRONTEND_FIXTURES=1 pytest -q tests/frontend_contract   # from the repository root
```

## Build and deploy

`npm run build` produces a standalone server in `.next/standalone`; run it with `node server.js` and the environment above.

The web server must reach the API over a private network. It needs no inbound access from the API.

There is no production authentication provider: a production build refuses the development identity unless explicitly overridden, and that override is only for controlled internal environments.
