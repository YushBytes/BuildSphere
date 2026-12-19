> Phase 13 Insights evidence is bounded, historical and not release certification. All unchecked gates below remain mandatory; owner approval is separate.

> Phase 8 adds local source-navigation and evidence-grounded study verification only. It does not satisfy deferred Auth0, GitHub/Google OAuth, passwordless email, recovery, abuse protection, private-repository authorization, erasure or production deployment requirements. [Phase 8 limits](phases/phase-08/REMAINING_LIMITATIONS.md). Owner visual/functional approval and exact-delivery CI remain separate review gates.

# V3 pre-production authentication and release gate

## Phase 12 Backend Testing Lab release gates

- [ ] Verify an explicitly authorized external HTTPS API, approved method/path/credential scope, permitted side effects and separately approved load budget. No external API is authorized for current development verification.
- [ ] Verify gVisor private-preview isolation and effective resource/HTTP budgets on the actual release host; Docker alone is insufficient for hostile imported code.
- [ ] Reproduce and resolve the intermittent inherited exhausted-process result-collection failure observed in Phase 12 candidate CI. The same unchanged isolation probe passed on retry; that does not establish sustained release-host stability. Preserve its PID, completion and timing assertions.
- [ ] Verify production-grade managed test credentials, rotation/revocation and evidence redaction/retention/erasure. The in-memory secret provider is controlled test infrastructure and is refused in production.
- [ ] Review cross-process inference admission and aggregate per-target capacity. Current load tests are sequential, capped at 30 requests and two requests/second per experiment; they are not production capacity benchmarks.
- [ ] Complete product-owner visual/functional acceptance, human accessibility assessment and any required database/internal-trace instrumentation. API-observed persistence is not a direct SQL trace or transaction proof.

See the [consolidated Phase 12 report](phases/phase-12/DELIVERY.md). All inherited gates remain open.

## Phase 11 AI User Testing Lab release gates

- [ ] Verify separate gVisor browser/application containers, tenant/version fencing, constrained relays, resource limits, cancellation and cleanup on the actual release host.
- [ ] Verify an explicitly authorized customer-owned live HTTPS target and its exact read-only path/asset grant. Controlled TLS fixtures are transport tests, not external customer verification.
- [ ] Review browser/screenshot/ARIA/console/network retention, sensitive application content and erasure. Screenshots can contain application-visible data.
- [ ] Review inference admission and capacity across production processes/hosts; current interpretation admission is per API process and browser slots are database-backed.
- [ ] Complete product-owner visual/functional acceptance, human accessibility assessment and physical-device testing. Simulated personas and automated axe checks are not human research or accessibility certification.

See the [consolidated Phase 11 report](phases/phase-11/DELIVERY.md). All inherited gates below remain open.

## Phase 10 private preview release gates

- [ ] Prove gVisor runtime, effective resource limits, cleanup and owner/version isolation on the actual release host and configuration.
- [ ] Review dedicated runtime-host operation, concurrent capacity, daemon access, temporary preview data and bounded log retention and erasure.
- [ ] Verify the production private access path and evaluate any proposed active browser capability as a separate isolation boundary before enabling it.
- [ ] Verify supported stack build provenance and any proposed offline dependency profile before enabling it.

See the [Phase 10 delivery report](phases/phase-10/DELIVERY.md). Phase 9 was conditionally accepted for development progression only. Its human audio, accessibility and native licensing gates remain open.

## Phase 9 voice release gates

Phase9.1 leaves these gates open. [Exact native/codec redistribution disposition and bounded synthesized-audio retention](phases/phase-09/SECURITY_AND_PRIVACY.md), [owner manual test checklist](phases/phase-09/ACCEPTANCE.md). Engineering cache/latency checks are not physical audio approval, erasure verification or packaging clearance.


- [ ] Product-owner visual and voice acceptance, including physical microphone capture, human listening/intelligibility, relevant English accents, real speaker stop timing and supported browser/device combinations. Injected fixtures and ASR readback do not satisfy these gates.
- [ ] Re-evaluate guarded-answer completion and semantic correctness on representative projects; preserve failed/rejected attempts and do not treat citation anchors as semantic proof.
- [ ] Verify sustained inference/visualization behavior and deployment-specific CPU/RAM/GPU budgets. Native speech preemption is unavailable; review admission and abuse limits for production capacity.
- [ ] Review distribution-specific GPL-3.0 phonemizer/eSpeak NG, FFmpeg configuration, native/model/voice notices and source obligations before packaging optional speech binaries or weights.
- [ ] Validate production transcript/task/cache retention and erasure, production network isolation and the existing external authentication/recovery/abuse-protection requirements. Local Phase 9 evidence does not waive them.

[Phase 9 security and privacy](phases/phase-09/SECURITY_AND_PRIVACY.md).

Product-owner decision recorded 11 December 2026: Phase 3 is conditionally accepted for local development progression. External provider configuration is deferred until pre-production deployment and release readiness. These requirements remain mandatory and unverified. Do not configure providers during the current local-development stage.

Use this checklist during the pre-production deployment/release-readiness stage, carry it into Phase 15 release readiness and Phase 17 final validation, and close it before any pre-production, production or externally accessible shared deployment. A later phase number or a green CI run does not waive the gate. Local isolated development/testing may continue under [Phase 3's conditional acceptance](phases/phase-03/DEVELOPMENT_ACCEPTANCE.md). Phase 4 was separately authorized for local implementation; that authorization does not waive this release gate.

The service owner/release reviewer must record the deployed commit, environment, verification date, sanitized evidence and reviewer for every item before checking it. No completion is recorded here.

| ID | Deferred mandatory requirement | Acceptance evidence required | Status |
|---|---|---|---|
| V3-REL-AUTH-01 | Real Auth0 tenant/application and production OIDC configuration | Correct region/privacy/retention review, actual discovery issuer/client, minimal scopes, exact callbacks/logout destinations, HTTPS, secrets held server-side; successful real-provider account/session lifecycle | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-AUTH-02 | GitHub OAuth connection | Own production OAuth app, correct upstream callback, minimal identity/email scopes, genuine new/returning user and denied-consent verification; repository access remains separately authorized | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-AUTH-03 | Google OAuth connection | Production consent/client configuration, exact upstream callback, minimal scopes, genuine new/returning user and error-path verification | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-AUTH-04 | Passwordless email | Real verified sender/domain and production delivery configuration; receive OTP, test invalid/expired/reused codes and account enumeration controls without logging secrets | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-AUTH-05 | Recovery | Real configured issuer recovery/re-entry process and delivery; applicable single-use/expiry/replay protections, generic errors, lost-access procedure and audited safe identity linking | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-AUTH-06 | External authentication abuse protection | Configure and exercise issuer protections for brute force, credential stuffing where applicable, registration/OTP/recovery abuse and delivery throttling; preserve and verify backend database rate limits/fail-closed behavior | DEFERRED — MANDATORY / UNVERIFIED |

## Additional Phase 5 release gates

Phase 4 acceptance and Phase 5 local development authorization do not waive these requirements.

| ID | Mandatory requirement | Owner phase and evidence | Status |
|---|---|---|---|
| V3-REL-SOURCE-01 | Actual private GitHub access with a narrowly scoped owner-authorized repository credential | Phase 15 release readiness; configure/verify the real managed secret store, real authorized import/ref resolution, permission denial/revocation, server-side secret audit and tenant isolation. Isolated MemorySecretStore/transports do not prove real-provider/store access. Account OAuth remains separate. | DEFERRED — MANDATORY / UNVERIFIED |
| V3-REL-ERASE-01 | Complete authorized project-data erasure | Phase 15 implementation, Phase 17 verification. Explicit owner confirmation; quiesce active acquisition/analysis jobs; remove eligible snapshots, scoped CAS blobs with reference accounting, artifacts, graphs, AI caches and temporary resources; retain only documented audit records and account for backup expiry. Prove cross-project/tenant data survives, interruptions recover safely, and the UI explains active-data erasure separately from retained backups/audit. | DEFERRED — MANDATORY / NOT IMPLEMENTED |

Archive/restore preserves data and cannot close V3-REL-ERASE-01. No instantaneous deletion from backups is promised. Keep both gates open until their own recorded evidence and owner release approval exist.

## Required release verification

- [ ] Complete all six requirements above with actual external-provider evidence using the preserved [Auth0 setup guide](phases/phase-03/AUTH0_SETUP.md).
- [ ] Backend production uses AUTH_MODE=oidc, ALLOW_DEV_IDENTITY_HEADER=false and existing safe production settings; web uses BUILDSPHERE_AUTH_MODE=oidc, BUILDSPHERE_ALLOW_DEV_IDENTITY=false, HTTPS and the exact BUILDSPHERE_PUBLIC_ORIGIN.
- [ ] Prove production startup rejects unsafe development identity combinations and cannot silently fall back. No test issuer or authorization helper is exposed.
- [ ] Verify registration, returning-user sign-in, verified email requirements, profile onboarding, private workspace ownership and session restoration with real configured methods.
- [ ] Verify state, nonce, PKCE, issuer/signature/audience, callback replay, unsafe redirect rejection, expiry, revocation and logout behavior against the actual configuration.
- [ ] Verify Secure/httpOnly/SameSite cookies, CSRF, cross-user/workspace isolation, denied role escalation and independently protected source/AI APIs.
- [ ] Re-run relevant automated, real-browser, accessibility and exact-release-commit CI checks; store sanitized results. Signed-fixture tests alone do not close external requirements.
- [ ] Update Phase 3 external acceptance criteria 8, 9, 17, 23 and 24 only after their own evidence passes. Keep failures/blockers explicit.
- [ ] Obtain explicit product-owner/service-owner approval for deployment/release. Local-development conditional approval does not satisfy this item.

This authentication supplement does not replace the broader [pre-deployment checklist](../final-completion/PRE_DEPLOYMENT_CHECKLIST.md), [security requirements](SECURITY_REQUIREMENTS.md), [frontend quality standard](FRONTEND_QUALITY_STANDARD.md) or future release-readiness gates. Keep secrets and real personal credentials out of published evidence.

## Phase 6 intelligence release follow-through

Local source-understanding evidence does not close the external authentication, private-repository credential, complete-erasure or deployment gates above. See the [Phase 6 report](phases/phase-06/IMPLEMENTATION_REPORT.md) and [AI quality review](phases/phase-06/AI_QUALITY_EVALUATION.md).

- [ ] Re-evaluate the approved local model/digest and source-grounded teaching on the intended deployment hardware and a broader representative corpus; independent human review remains outstanding.
- [ ] Verify source/version/tenant-bound retrieval and stored-result/cache integrity in the release environment, including unavailable source and revoked access.
- [ ] Measure release workload latency, cooperative cancellation, rendering, resource limits and model-unavailable behavior. Nonstreaming TTFT and unmeasured GPU FPS are not passed targets.
- [ ] Retain visible uncertainty, unsupported-language/excerpt disclosure, reduced-motion and accessible source alternatives. Obtain the product owner's Phase 6 visual and functional decision separately; do not infer Phase 7 authorization.


## Phase 7 local verification boundary — 13 December 2026

Phase 7 source/graph/AI/browser/CI verification does not close any external authentication or deployment requirement in this checklist. Auth0 configuration guidance is preserved; provider registration and real GitHub/Google/passwordless/recovery/abuse verification remain mandatory at the separately authorized release-readiness stage. The application continues locally with explicitly enabled, visibly unverified development identity and existing isolated issuer tests. No row above is promoted to PASS by Phase 7.
