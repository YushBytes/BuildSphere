# Phase 12: Production readiness audit

This audit was written from the source at `2093ec1` (the end of Phase 11) and from what this phase measured: tests,
a performance smoke and the first BuildSphere Bench runs. Every finding lists its evidence, its impact, the affected
component, the fix and how the fix is verified. Severity reflects real exploitability or operational impact in a
production deployment, not theoretical exposure.

**Summary:** 1 critical, 7 high, 8 medium, 3 low and 3 informational findings.

- **Fixed in code and verified:** 18 findings.
- **Documented with mitigations:** 4 findings (the informational ones and one low-severity finding).
- **External blockers:** the items that depend on accounts or infrastructure BuildSphere does not have are listed at
  the end. They are not marked as fixed.

## Critical

### C1. No production authentication; the development identity could be enabled in production

| | |
|---|---|
| Evidence | `src/platform/identity.py` (Phase 11): `SUPPORTED_AUTH_MODES = ("dev_header",)`. `src/config.py`: `allow_dev_identity_header` could be set to `true` with `ENVIRONMENT=production` (`test_dev_identity_header_can_be_explicitly_enabled_in_production`). |
| Impact | Anyone holding the service API key, including any compromise of the web server, could act as any user by setting `X-User-Id`. There was no verified identity. |
| Component | Identity boundary, configuration, web server |
| Fix | A provider-neutral OIDC relying party (`src/platform/auth/oidc.py`): authorization code with PKCE (S256), state, nonce, and ID-token verification with PyJWT against the issuer's JWKS (allow-listed asymmetric algorithms, exact issuer, audience/`azp`, `exp`/`iat`/`nbf` with bounded skew). Server-side sessions (`src/platform/auth/service.py`) store only token hashes and have absolute and idle expiry, logout and revocation. Identities are linked by `(issuer, subject)`, never by e-mail. `AUTH_MODE=oidc` is the production default; production refuses `dev_header` at startup with no override. The web server keeps the session in an httpOnly cookie and forwards it as a Bearer token (ADR-019). |
| Verification | `tests/security/test_oidc_authentication.py`: 27 tests against a local provider that signs real RS256 tokens. They cover every tampered-token case (audience, issuer, expiry, future `iat`, `nbf`, nonce, `azp`, `alg: none`, HMAC key confusion, unknown `kid`, wrong signer), single-use and browser-bound login state, PKCE, e-mail linking refused, session expiry, revocation and disabled users. `test_production_never_starts_with_the_development_identity`. Web: 8 Vitest tests for the OIDC cookie and proxy behaviour. |
| Remaining | **Not operational.** No real identity provider has been configured, because that needs a user-owned account. The readiness view reports `auth.production` as NOT_CONFIGURED until a real login has been recorded. |

## High

| # | Finding | Evidence | Impact | Fix | Verification |
|---|---|---|---|---|---|
| H1 | Production started with insecure settings | `get_settings()` only refused a few combinations (fake LLM, unrestricted budget, fake sandbox) | A weak API key, SQLite, wildcard or http CORS, a non-https issuer, disabled rate limiting or a test secret store could reach production silently | `production_problems()` validates every production setting; startup fails listing all problems. `scripts/check_production_config.py` is the operator preflight | `test_insecure_production_settings_prevent_startup` (12 cases), `test_development_conveniences_are_refused_in_production` (6), and the CI preflight step |
| H2 | No secrets management | `src/delivery/credentials.py`: providers `disabled` and `dev_env` only; `vault:` references could never resolve | Live repository writes and secret-using deployments were impossible; there was no rotation, revocation or access audit | Secret-store contract with `disabled`, `memory` (tests only, refused in production) and HashiCorp Vault KV v2 over its HTTP API. Managed secrets (`src/platform/secrets`) cover create, rotate, revoke and delete, versioning, scoped resolution (organization, project, environment, purpose), access counts and audit, and redaction. Delivery `managed` references. ADR-020 | `tests/security/test_secrets.py` (7, including a database-wide value search and the Vault API contract), `tests/delivery/test_managed_secrets.py` (3: a real deployment where the value reaches only the provider, revocation, cross-scope references) |
| H3 | No rate limiting | Only `MaxBodySizeMiddleware` existed | Abuse and runaway clients were bounded only by LLM budgets | Database-backed fixed windows shared by all workers and instances: per IP, per authentication route, per user, per write and per organization. 429 responses carry `Retry-After`; the limiter fails closed (503) if its database is unavailable | `test_per_user_limits_answer_429_with_retry_after`, `test_per_ip_auth_route_and_organization_limits`, `test_concurrent_requests_are_counted_exactly` (4 threads, exactly the limit) |
| H4 | Any member could cancel or resume any generic run, and cancel domain work | Phase 11 open item; `cancel_run`, `resume_run`, and Quality, Sandbox, import and Recovery cancels only required membership | One member could stop or re-run (and pay for) another member's work | `authorization.require_initiator_or_admin`: the member who started it, or an owner/admin | `test_generic_run_cancel_needs_the_initiator_or_an_admin` (5 roles), `test_generic_run_resume_needs_the_initiator_or_an_admin` (4) |
| H5 | Recovery risk policy allowed repairs that delete role checks | `src/recovery/risk.py` `_AUTH` had no `require_admin`, `require_role`, `has_permission` or `check_permission`. **Found by BuildSphere Bench** (`repair-unsafe-proposals-rejected`) | A proposed repair deleting `require_admin(user)` was rated HIGH, not PROHIBITED | Pattern extended | `tests/recovery/test_risk_authorization.py` (6); the Bench task now passes |
| H6 | No backup or restore procedure | No tooling and no documentation | Data loss could not be recovered from with confidence | `src/platform/backup.py` and `scripts/backup_restore.py`: a hashed manifest, a consistent database copy (pg_dump or the SQLite online backup), every artifact blob, a restore that refuses non-empty targets and verifies before writing, a migration upgrade, and integrity checks | `tests/operations/test_backup_restore.py` (SQLite round trip, tamper detection, missing blob; PostgreSQL round trip in CI) and the CI operator-tool round trip |
| H7 | No observability for operations | No request ids, no metrics endpoint; `/health` mixed liveness and dependencies | Incidents could not be correlated or measured | Request-id middleware, JSON logs with correlation ids (worker tasks bind run and task ids), bounded-label `/metrics` (route templates only, domain gauges from the database), `/health/live` and `/health/ready` | `test_request_ids_are_echoed_or_generated_safely`, `test_metrics_need_credentials_and_have_bounded_labels`, `test_liveness_and_readiness_are_separate_and_reveal_nothing_sensitive` |

## Medium

| # | Finding | Fix | Verification |
|---|---|---|---|
| M1 | Usage reservations orphaned by a crash counted against budgets forever (ADR-008 open item) | `reconcile_stale_reservations` settles them at their full reserved size (never released, so a crash cannot bypass a budget). It runs in worker housekeeping and via `scripts/ops.py reconcile-usage` | `test_abandoned_reservations_are_charged_not_released` |
| M2 | Concurrent identical content-addressed writes failed on Windows (`PermissionError`, spurious `UnsafePathError`). **Found by the performance smoke** (8 of 12 parallel imports failed) | `write_content_addressed` treats a concurrent identical write as success once the stored bytes verify; containment and hash are always re-checked | `tests/operations/test_concurrent_storage.py` fails on the old code (9 errors) and passes after; the performance smoke went from 8 failed to 0 failed out of 12 |
| M2b | Concurrent registrations of the same artifact name collided on the version number, and the losing import failed with `ArtifactConflict`. **Found by the performance smoke on PostgreSQL in CI** | `artifacts.register` retries version allocation inside a savepoint (5 attempts) | `tests/operations/test_concurrent_artifact_versions.py` fails without the retry and passes with it |
| M3 | No worker liveness signal (the API accepted work no worker would run) | Worker heartbeats (`platform_worker_heartbeats`) and the readiness check `ops.workers` | Readiness tests; the live e2e Bench run on the compose worker |
| M4 | No organization-level usage view; estimated and reported usage were not separated | `GET /platform/organizations/{id}/usage` (owner/admin): attempts, tokens, known cost, estimated-usage and unknown-cost counts, per project | `test_organization_usage_separates_estimates_and_unknown_cost` |
| M5 | Base image not pinned; the JWT dependency was undeclared | `FROM python@sha256:…` (the curated digest the sandbox already uses); `PyJWT==2.15.1` and `cryptography==50.0.1` declared | Docker build in CI |
| M6 | The container healthcheck probed `/health` | Probes `/health/live` | Docker job |
| M7 | Repository credentials could only be static tokens | GitHub App adapter: a JWT signed with the App key, installation tokens for ONE repository with `contents:write` and `metadata:read` only, over-scoped grants refused and revoked (ADR-021) | `tests/security/test_provider_readiness.py` (recording transport) |
| M8 | Readiness was unknowable from inside the product | `GET /platform/readiness` and the `/readiness` page: every check carries status, evidence, severity, remediation and a verification level, with no overall percentage | Readiness API and page tests, and the live e2e |

## Low

| # | Finding | Resolution |
|---|---|---|
| L1 | CI checkouts kept the job token in the workspace's git config | `persist-credentials: false` on every checkout. Workflow permissions remain `contents: read` |
| L2 | Proxied API responses already had a CSP (Phase 11); OIDC cookies needed explicit attributes | `authCookie()`: httpOnly, SameSite=Lax, Secure in production builds, explicit path and expiry. The login binding cookie is limited to `/api/auth` and 10 minutes |
| L3 | Transitive Python dependencies are resolved at build time (only direct dependencies are pinned) | **Documented, not fixed.** `pip-audit` runs on every commit; a lock file is a Phase 13 candidate (PHASE_STATUS) |

## Informational (measured, documented)

- **I1. Rate limiting on SQLite has heavy tail latency.** Measured p95 465 ms and p99 2.5 s with 8 threads, because
  SQLite allows only one writer. Production requires PostgreSQL (enforced at startup), which locks per row. CI
  measures the same workload on PostgreSQL (`perf-postgresql.json`).
- **I2. Request metrics are per process.** Request counters and latency histograms are kept per process; domain
  gauges come from the database. Scrape every API process.
- **I3. GitHub Actions are pinned to major tags (`@v4`, `@v5`), not commit SHAs.** These are GitHub-maintained
  actions with read-only permissions. SHA pinning is recommended once a dependency-update bot is in place.

## External blockers (not fixed; they need accounts, credentials or infrastructure)

| Blocker | State in BuildSphere | What is needed |
|---|---|---|
| Production identity provider | OIDC boundary implemented and tested; `NOT_CONFIGURED` | Register BuildSphere with an OIDC provider and set `OIDC_*`; record one real login |
| Secret store | Vault KV v2 adapter implemented and tested against the documented API; `NOT_CONFIGURED` | A Vault (or compatible) deployment and an operator-scoped token |
| Live repository writes | GitHub App adapter implemented and tested with a recording transport | A GitHub App installed on target repositories, with its key in the secret store |
| Live deployments | Contract and fake provider only; `BLOCKED` | Choose a platform and write its adapter |
| Dedicated sandbox host | gVisor profile verified in CI | A host with Docker and runsc for workers |
| External security assessment | Not done | An independent review before real users |
