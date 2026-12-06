# Production security architecture

What protects a BuildSphere production deployment, where each control lives, and how it is verified. The decisions
behind it are in ADR-019 to ADR-023. The topology and trust boundaries are in ADR-022.

## Implemented, tested, configured: be precise

| Control | Implemented | Tested | Needs external configuration | Exercised against a real external system |
|---|---|---|---|---|
| OIDC authentication and sessions | ✅ | ✅ local OpenID provider (real RS256 tokens) | Identity provider registration | ❌ |
| Development identity refused in production | ✅ | ✅ | — | — |
| Role and resource authorization (initiator or admin) | ✅ | ✅ owner, admin, member, other member, outsider | — | — |
| Secret store (Vault KV v2) and managed secrets | ✅ | ✅ recording transport and memory store | Vault address and token | ❌ |
| GitHub App repository credentials | ✅ | ✅ recording transport | App, installation and key | ❌ |
| Live deployment provider | ❌ contract only | ✅ contract suite on the fake provider | Platform choice and adapter | ❌ |
| Rate limiting (shared database) | ✅ | ✅ including concurrency | — | — |
| Production configuration validation | ✅ | ✅ | — | — |
| Sandbox isolation (gVisor, no network, no host secrets) | ✅ (Phase 6) | ✅ CI real runtime | Dedicated host | ✅ in CI (gVisor) |
| Backups and restore | ✅ | ✅ SQLite locally; PostgreSQL in CI | Schedule and off-host storage | Restore tested in CI on disposable PostgreSQL |
| Observability (request ids, JSON logs, metrics, health) | ✅ | ✅ | Scraper and log shipping | ❌ |

## Identity

```
Browser ── GET /api/auth/login ──> web server: random binding -> httpOnly cookie (path /api/auth, 10 min)
                                     │ POST /auth/oidc/login {binding}
                                     ▼
                                   API: state (hash), binding (hash), nonce, PKCE verifier -> auth_login_states
                                     └─ authorization URL (code_challenge S256, state, nonce)
Browser ── redirect to provider ── signs in ── redirect to /api/auth/callback?code&state
web server ── POST /auth/oidc/callback {code, state, binding} ──> API:
   consume state (single use) -> check expiry and binding -> exchange code + verifier -> verify ID token
   -> map (issuer, subject) -> user -> session (token returned once; SHA-256 stored)
web server: session token -> httpOnly, SameSite=Lax, Secure (production) cookie bs_session
Every API call: X-API-Key (service) + Authorization: Bearer <session>  (X-User-Id ignored in oidc mode)
```

Failures return a generic `login_rejected`. The precise reason is logged server-side by code only, never with
tokens. Sessions expire absolutely and after inactivity, and can be revoked: one session, all of a user's sessions,
or by an operator (`scripts/ops.py revoke-sessions`).

## Authorization

- Every project route resolves the project through the caller's membership (Phase 11 isolation matrix: 168
  operations).
- Approvals, policies, secrets, releases, deployments and Bench runs need an owner or admin.
- Cancel and resume need the member who started the work, or an owner or admin (generic runs, sandbox jobs, quality
  runs, imports, recovery cases, Bench runs). Delivery cancellation is admin-only.
- Domain-owned runs (sandbox, quality, recovery, delivery, bench) cannot be controlled through the generic run
  endpoints.

## Secrets

Values live only in the secret store. BuildSphere stores references and lifecycle metadata. Each layer is guarded:

- **Sandbox:** jobs get only allow-listed environment variables (`SAFE_ENV_KEYS`). `GITHUB_TOKEN`, `AWS_*` and similar
  are refused (`ENV_NOT_ALLOWED`; Phase 6 tests, and Bench task `sandbox-policy`).
- **Deployments:** resolved values go to the deployment provider call and nowhere else. The fake provider records
  secret *names* only.
- **Audit:** metadata refuses keys such as `secret`, `token` and `password`. Secret access is audited without values.
- **Errors:** provider error bodies are dropped; `redact()` removes known values and their base64 forms.
- **Verification:** `tests/delivery/test_managed_secrets.py` searches every table, the logs, reports, events,
  deployment and sandbox responses for the value after a real deployment.

## Abuse and cost controls

- **Rate limits:** per IP, per authentication route, per user, per write, per organization (429 with `Retry-After`).
- **Body size limits** (Phase 1); sandbox concurrency per organization and project (Phase 6).
- **LLM budgets** reserved per attempt and enforced (ADR-008), with abandoned reservations charged by worker
  housekeeping.
- **Agent step, tool and approval limits** (Phase 4); task deadlines and retry budgets (Phase 3).
- **Bench runs:** at most 200 tasks, time limit, token budget.

## Startup refusal in production

`production_problems()` refuses to start when any of these holds:

- `AUTH_MODE` is not `oidc`, or the development header is enabled;
- `OIDC_*` is missing, or the issuer or redirect URI is not HTTPS;
- `API_KEY` is shorter than 32 characters;
- the database is not PostgreSQL;
- CORS is a wildcard or not HTTPS;
- rate limiting is not the database backend;
- the secret store is a test store, or Vault is configured without HTTPS;
- a fake LLM script is set;
- `METRICS_TOKEN` is shorter than 32 characters.

Existing refusals remain: fake LLM, sandbox or delivery providers; unrestricted budgets; non-gVisor sandbox;
development secret provider.

## Not claimed

BuildSphere is **not production ready**. The readiness view lists the critical blockers (identity provider, secret
store, backups scheduled off-host, workers, hardened sandbox host). An external security assessment has not been
done.
