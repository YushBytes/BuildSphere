# Security readiness audit

Revision audited: `8edef64981c8387ba6cec111826f8ce9636c8696`. Evidence is separated into code, tests/CI, external configuration, and operational evidence.

## Controls verified in source and test design

| Boundary | Implementation/evidence | Remaining limit |
|---|---|---|
| API and identity | `src/auth.py`, `src/platform/identity.py`, `src/platform/auth/oidc.py`; OIDC security tests use locally signed RS256 tokens and adversarial claims | No real issuer/client registration or live login. `dev_header` is an unverified identity and must never serve real users. |
| Web session | `web/src/lib/server/identity.ts`, auth routes and tests; OIDC token remains httpOnly server cookie and proxy forwards Bearer token | Deployment must use HTTPS and a correctly scoped web/API boundary. No real provider is configured. |
| Authorization and tenancy | Central platform authorization, project lookups and resource ownership; `tests/integration/test_tenant_isolation.py` exercises foreign organization/project/resource ids on PostgreSQL and SQLite in CI | No member invite/role administration endpoints. Test matrix covers implemented endpoints only. |
| Approval integrity | Snapshot, plan, operation, proposal, changeset, release and deployment hashes are rechecked server-side; integration tests exercise wrong/replayed hash refusals | Human decision and account governance remain necessary. |
| Secret handling | `src/platform/secrets/stores.py` Vault KV v2, `src/platform/secrets/service.py`, delivery resolution, audit redaction; tests use recording transport and assert values do not leak | No Vault service/token is configured or live exercised. `disabled` fails closed; no production secret operation is available until configured. |
| GitHub App | `src/delivery/github_app.py` limits installation token to one repository and requested `contents:write`/`metadata:read`; provider contract tests use recording transport | No App, installation, key in Vault or live write test. Do not use a personal token or real repository for verification. |
| Sandbox | `src/sandbox/docker_backend.py` executes an argument array, requires gVisor in hardened mode, disables network, uses read-only root/input, drops capabilities, sets resource limits, refuses image pulls and reconciles containers; real-runtime CI tests run with runsc | CI host is not a dedicated production tenant boundary. No independent escape assessment or production host exists. Docker daemon access is a high-trust worker boundary. |
| Recovery and Delivery | Risk classification, exact hash approvals, source checks, immutable artifacts, independent Quality verification, provider errors normalized and fake providers labelled | Live repository/deployment behavior is not proven. Never enable writes without scoped provider configuration and an authorized disposable test target. |
| Abuse/cost controls | Database-backed rate limits, request-size limits, usage reservation/settlement, bounded task/agent/Bench execution and startup preflight | Production requires PostgreSQL; SQLite has measured tail latency. Proxy forwarded-IP trust must only be enabled behind a sanitizing trusted proxy. |
| Logging/metrics | Request correlation and structured logs; bounded metrics labels and protected endpoint; `docs/operations/OBSERVABILITY_AND_RUNBOOKS.md` | No production scraper, log sink, retention, alerting or review of real traffic configured. |
| Dependencies | CI runs `pip-audit` and `npm audit`; lockfiles exist for npm and Python direct requirements are declared | Python transitive dependency lock/hashes are a known gap; Actions are pinned to major tags rather than immutable commit SHAs. |

## Configuration and verification required

Production preflight (`scripts/check_production_config.py`) rejects missing/unsafe required values such as OIDC HTTPS issuer/redirect, client ID, a >=32-character service API key, PostgreSQL, HTTPS allowlisted CORS origins, shared database rate limiting, Vault rather than a test store, and production-safe LLM/sandbox settings. Run it with a secret manager-injected environment; it prints setting names/status, not values.

Protocol tests do not prove external account configuration. Before exposure to real users, record: verified login and logout against the selected OIDC provider; Vault create/resolve/rotate/revoke and audit evidence; a scoped GitHub App write to a disposable repository if writes are needed; production-like tenant/security checks; and independent sandbox review.

## Security verdict

Strong fail-closed controls and broad CI security tests are present. BuildSphere is **not production-ready** because external identity, Vault, production infrastructure and independent sandbox/security assessment are absent. See `docs/security/SECURITY_OVERVIEW.md` and ADR-019 through ADR-023 for the complete threat boundaries.
