# Phase 3 implementation report

11 December 2026. Phase 2 approval is recorded at 607576b8a4ef6168bc8cbdbd3d378fa02243a8cd. Phase 3 is implemented for review with external identity configuration blocked. Phase 4 has not started. Product-owner approval has not been granted for Phase 3.

## A. Executive summary

Public landing, interactive source map, unified provider entry, verified profile onboarding and strengthened session boundaries are implemented. Existing authenticated home and project tools remain the destination after onboarding. The master specification selects GitHub-first, Google and passwordless email entry, so conditional password-field requirements do not introduce a second credential database.

## B. Visual design

Teal and graphite editorial composition, oversized typography and source-connected selection reuse the approved Three.js Observatory. The explicitly public Relay sample contains eight curated entities. Hero selection changes source context and relationships. The full Observatory opens on demand. Native controls, reduced motion and a readable entity alternative preserve access. Sections communicate current source analysis, local Qwen and citations, and identify broader testing, voice and evolution as future phases. No customer metrics, borrowed logos or unsupported guarantees are published.

## C. Skills and tools

See [design and research ledger](DESIGN_AND_RESEARCH.md). Installed frontend design guidance informed composition and browser finish checks; Playwright guidance supported real-browser evidence; image generation produced a concept separately labeled from implementation. No new graphics library or authentication SDK was installed.

## D. Authentication architecture

[Auth0 selection](PROVIDER_SELECTION.md), [architecture](AUTHENTICATION_ARCHITECTURE.md), [API and lifecycle](API_AND_DATA.md) and [owner setup](AUTH0_SETUP.md) document the decision. The existing backend verifies OIDC and issues hashed opaque sessions. Browser credentials stay in httpOnly cookies. Internal user IDs, memberships, project ownership and authorization stay in BuildSphere. GitHub repository authorization is separate from account authentication.

## E. Security verification

The actual browser observed unauthenticated private access 401, cross-account access 403, forged onboarding fields 422 and cross-origin cookie writes 403. Logout invalidated the previous session, producing 401. Secure, httpOnly, SameSite=Lax cookie attributes were inspected. Callback, expiry, replay, linking, isolation and unsafe production-mode regressions are covered by backend/frontend suites. [Threat model](THREAT_MODEL.md) describes limits; this is not a penetration-test certification.

## F. Functional verification

Anonymous navigation and source demo, invalid URL validation, isolated signed-identity registration, verified onboarding, immediate initial workspace entry, reload restoration, returning-account project access, Observatory evidence and existing local Qwen were exercised against the running application. Only the test issuer transport was controlled; the real backend validated signed tokens, PKCE and session ownership. External Auth0/GitHub/Google/email delivery has not been exercised.

## G. Performance and accessibility

See [measured browser report](PERFORMANCE_AND_ACCESSIBILITY.md). All six requested landing/registration/sign-in viewports were captured. Verified onboarding was also captured at all six requested sizes without overflow. Scoped desktop/mobile axe checks, keyboard entry, reduced motion and WebGL failure were exercised. Phase 2 software-renderer limits remain applicable.

## H. Testing

[Test report](TEST_REPORT.md) separates local results, browser verification and exact-commit hosted checks. No test assertions or CI thresholds were weakened. Local Docker daemon was unavailable; hosted Docker/runtime jobs are required before delivery can pass.

## I. Acceptance

[Every criterion](ACCEPTANCE.md) is recorded with evidence and external blockers. Visual quality remains subject to owner review.

## J. Browser evidence

[Screenshot index and walkthrough](SCREENSHOT_INDEX.md) distinguish runtime captures from the generated concept. All accounts and project data are isolated fixtures. Private runtime files, local TLS keys and provider-helper logs are excluded.

## K. GitHub delivery

Authorized branch is feature/buildsphere-v3. Implementation and documentation use focused Conventional Commits. Exact final SHA and the matching seven-job CI run are reported in the publication receipt and chat after completion. [Branch CI](https://github.com/YushBytes/BuildSphere/actions/workflows/ci.yml?query=branch%3Afeature%2Fbuildsphere-v3) is only a discovery link, not proof of a particular commit. Main and V2 are not delivery targets. Protected unrelated local files remain untouched.

## L. Remaining risks

No external provider is registered. Owner must configure Auth0, upstream OAuth applications and email delivery, review provider privacy/region/retention, and rerun actual-provider journeys. Recovery and abuse protections depend partly on provider configuration. Existing audited operator-only identity linking is retained; no self-service linking interface is delivered. No password database or local password reset flow applies to the selected passwordless design. Provider migration requires controlled identity migration. Local single-run measurements do not establish production performance.

## M. Readiness decision

BLOCKED BY VERIFIED TECHNICAL OR CONFIGURATION ISSUE: real external identity and mail configuration is missing. Feasible product code and local verification are available for owner review. Neither full external-auth completion nor owner approval is claimed.
