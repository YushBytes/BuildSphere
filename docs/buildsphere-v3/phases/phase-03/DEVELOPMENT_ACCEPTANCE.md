# Phase 3 conditional development acceptance

**Phase 3: CONDITIONALLY ACCEPTED FOR LOCAL DEVELOPMENT PROGRESSION ONLY. External authentication verification remains outstanding. Phase 4 awaits a separate implementation prompt.**

## Product-owner decision — 11 December 2026

The product owner conditionally accepted Phase 3 for local development progression only and deferred external Auth0 configuration until pre-production deployment and release readiness. This supersedes the earlier Phase 3 development-progression blocker; it does not grant production authentication acceptance or authorize Phase 4 implementation.

Preserve the existing OIDC architecture, session validation/revocation, secure-cookie and CSRF protections, workspace ownership and tenant authorization. Continue using explicitly enabled, visibly labeled local development identity and the isolated signed OIDC test issuer where appropriate. Neither is evidence of real external authentication. Production must retain verified OIDC and reject development identity; no startup checks, warnings, assertions or security boundaries may be weakened.

Auth0, GitHub OAuth, Google OAuth, passwordless email, recovery and external abuse protection are **deferred mandatory release requirements**, not waived or passed criteria. Do not configure providers now. Complete and verify them before pre-production or production deployment, using the preserved [Auth0 setup guide](AUTH0_SETUP.md) and [V3 pre-production release checklist](../../PRE_PRODUCTION_RELEASE_CHECKLIST.md). Local development may progress without those credentials. Wait for a separate Phase 4 implementation prompt.


## Scope and evidence

The owner decision approves local development progression and does not convert unverified external-provider criteria into PASS. Acceptance criteria 8, 9, 17, 23 and 24 remain BLOCKED for external verification, deferred to the mandatory release gate. Existing operator-only audited identity linking remains unchanged; no self-service linking is claimed.

Implementation baseline `66abb19ddc52664dbc9296be966fe61579defd4f` passed [all seven hosted CI jobs](https://github.com/YushBytes/BuildSphere/actions/runs/48721275218), including 1,077 PostgreSQL passes / 21 conditional skips, 1,071 SQLite passes / 24 conditional skips, 106 frontend tests, 58 desktop/mobile browser tests and five live Compose browser journeys. Those are implementation-baseline results, not a claim about a later documentation commit. Runtime evidence is indexed in [screenshots](SCREENSHOT_INDEX.md). Publication of this documentation decision is separately verified against its remote commit.

## Local development profiles

Use the existing ignored environment files, matching service API key and disposable/local development database. Preserve ordinary migration and worker startup instructions; this decision changes no application code or local configuration.

| Profile | Existing configuration and behavior | Boundary |
|---|---|---|
| Explicit local development identity | Backend ENVIRONMENT=development, AUTH_MODE=dev_header, ALLOW_DEV_IDENTITY_HEADER=true; web BUILDSPHERE_AUTH_MODE=development. Use npm run dev and the existing /onboarding flow to create/select a local user. BUILDSPHERE_API_URL and BUILDSPHERE_API_KEY remain server-only. | Unverified identity, existing warning banners visible; local development only. Membership and project authorization still apply. |
| Isolated signed OIDC tests | Existing tests/security OIDC fixtures provide a disposable RS256 issuer, PKCE/state/nonce and real backend session verification. Frontend OIDC tests use their existing isolated settings and TLS where required. | Test issuer is not an Auth0 tenant or a public login service. Keep it confined to isolated test runs; never expose test authorization helpers as product routes. |
| Pre-production / production | Verified real OIDC, development override disabled, exact callbacks, HTTPS, secure cookies, rate limits and existing production startup checks. | Not approved by this decision. All deferred release requirements and actual-provider evidence must be completed first. |

A local production-build test may use the existing explicitly enabled web development override only with a development backend, isolated local test data and visible warnings. It never authorizes a production backend to accept development identity. No credentials or session secrets belong in chat, source control or browser storage.

## Current disposition

- Local development progression: conditionally accepted by the product owner.
- External authentication/recovery/abuse verification: outstanding, mandatory before release.
- External provider configuration during remaining local development: deferred; do not perform it now.
- Phase 4 implementation: not started; await the separate prompt.
- Pre-production or production release approval: not granted.

## Documentation-change verification

A fresh focused run of `npm test -- src/lib/server/server.test.ts src/test/integration/shell.test.tsx` passed all 30 tests across two files. These checks cover the existing development identity adapter/onboarding shell and production/session security boundaries. Application code, environment files, dependency manifests and the Auth0 setup guide are unchanged by this owner-decision update. The earlier actual local signed-issuer/browser and hosted development-identity journeys remain evidence for the unchanged implementation; no external provider verification is claimed.
