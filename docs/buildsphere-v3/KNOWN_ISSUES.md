# Known issues, missing evidence and limitations

## Current Phase 5 limitations — 11 December 2026

Phase 4 is accepted for development progression. Phase 5 is locally implemented/verified and awaits final publication/CI verification and owner visual/functional approval. Read [current limitations](phases/phase-05/REMAINING_LIMITATIONS.md), [language coverage](phases/phase-05/LANGUAGE_CAPABILITY_MATRIX.md), [acceptance](phases/phase-05/ACCEPTANCE.md) and the [mandatory release gates](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Phase 6 is not authorized.

JS/TS now use structured Tree-sitter extraction with explicitly partial/dynamic/alias limits; SQL remains heuristic. Public acquisition, explicit local folder/archive/specification and bounded public observations are implemented. Managed-reference private architecture is tested, while actual external private GitHub/managed-store verification is deferred. Local Qwen source citations and model-off deterministic behavior were exercised. Complete erasure is not implemented; archive/restore preserves data. Local Docker was unavailable; hosted exact-commit PostgreSQL/Compose verification is required. External Auth0/social/email/recovery/abuse gates remain mandatory and unverified.

The gap/environment statements below describe earlier audit states and are historical, not the current Phase 5 capability inventory.

## Historical phase authorization — 11 December 2026

**Phase 3: CONDITIONALLY ACCEPTED FOR LOCAL DEVELOPMENT PROGRESSION ONLY. External authentication verification remains outstanding. Phase 4 awaits a separate implementation prompt.**

See [owner decision](phases/phase-03/DEVELOPMENT_ACCEPTANCE.md) and the [mandatory pre-production release checklist](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Auth0, GitHub OAuth, Google OAuth, passwordless email, recovery and external abuse protection are deferred to that gate and remain unverified. Preserve production OIDC/security requirements and the [Auth0 guide](phases/phase-03/AUTH0_SETUP.md). Do not configure external providers now. Earlier phase-status records below are historical.

Confirmed existing gaps: private import 501; no live deployment provider; Gemini-only real factory selection; JS/TS/SQL heuristic analysis; organization/workspace UX inconsistent with V3; missing voice and microphone blocked by current permissions header; general browser/API labs and authenticated private preview not implemented. Existing soft archive does not establish full deletion/retention semantics. Scripted Bench has two task-quality failures despite reproducible harness success.

Environmental limits: Docker engine unavailable, no isolated local PostgreSQL setup, limited free disk/RAM/VRAM, bundled Playwright browser absent, restricted-shell process/network permissions, missing dependencies in `.venv` and absent pip-audit. Pinned `.venv312` is available read-only. See current baseline for exact local failures and alternate browser outcomes; do not convert environmental failures into passes.

Unverified: real OIDC and GitHub/Google/email account linking, private repository authorization, Vault service, live GitHub App write, real-model quality/latency, AMD acceleration, full V3 graphical performance, dedicated production gVisor isolation, independent security review, arbitrary-stack previews and deployment capacity. Future work is not an existing defect unless a claimed supported behavior fails.

Historical CI trigger gap: subsequently corrected by the authorized one-line V3 push filter; all jobs and gates retained. Exact final pushed SHA status belongs in [CI log](CI_VERIFICATION_LOG.md); earlier V1/V2 green runs are baseline evidence only. Owner approval for Phase 1 and later visual/architecture decisions remains pending. [Risk register](phases/phase-00/RISK_REGISTER.md) provides priorities and gates.

## Final Phase 0 test disposition

The full safe Python baseline had 1,055 passes, 3 Windows link-permission failures and 9 skips. Outside the restricted shell, two junction cases passed and one symlink case skipped because the host disallows the operation. Thus the local security-link behavior is still not fully verified. Do not remove tests, change host security or weaken assertions. Current exact V2 CI is complementary Linux evidence, not proof for a later V3 SHA.

## Observed correction CI accessibility finding — R-31

On tested correction SHA 7979a18, run 48500168104 initially failed the mobile configured-sign-in axe contrast case: 4.31:1 measured versus 4.5:1 required on the entry story paragraph. The requested unchanged-job rerun succeeded, but the same case was classified flaky (53 passed, 1 flaky, 2 skipped). The first failure and repeat are retained in [finding evidence](phases/phase-00/evidence/frontend-contrast-finding.json) and the [CI log](CI_VERIFICATION_LOG.md).

The cause is unverified. Animation timing is plausible from source and a bounded local observation, but local axe did not reproduce the failure. No assertion was removed or weakened and no frontend code was changed. A separately authorized focused fix/investigation is future work, not Phase 1 implementation already performed. Green workflow status does not resolve R-31 or grant final visual/accessibility approval.


## R-31 repair status

The subsequent final-SHA run reproduced desktop and mobile failures. The owner authorized a focused repair. [Deterministic red/green evidence](phases/phase-00/ACCESSIBILITY_REPAIR.md) identifies animated ancestor opacity as the cause and records 20 passing checks without retries after removing opacity interpolation. Translation and accessibility assertions remain. The earlier unresolved/diagnostic statements above are historical checkpoints. Hosted final-SHA verification and owner visual approval remain separate.


## Phase 1 shared intelligence

The Phase 1 explanation model may give semantically unsupported answers with valid references. Operational assertions are screened against a narrow static-source rule; scope and model-quality limitations are in the [evaluation report](phases/phase-01/MODEL_EVALUATION_REPORT.md).


## Phase 1 quality correction

The 85% supported-task gate now passes on the frozen corpus (18/18, with 12/12 unsupported abstentions). Semantic truth remains limited on novel unstructured questions. The literal fact resolver covers narrow, unambiguous question forms. Global admission and configurable fleet-wide model concurrency remain open; use the documented single API process and single worker profile.


## Phase 2 Observatory

The Observatory is bounded by the existing graph endpoint. Browser fallback and quality profiles are available. Large-scale scene streaming, comprehensive long-session and physical GPU measurements, and final owner review remain open. [Phase 2 verification](phases/phase-02/COMPLETION_REPORT.md)
