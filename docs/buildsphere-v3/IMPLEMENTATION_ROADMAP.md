# Approved implementation roadmap and permanent phase gate

## Phase 4 authorization and implementation — 11 December 2026

Phase 4 implementation and local verification evidence are prepared for product-owner review; final publication and exact-commit CI must be verified in the delivery handoff. Phase 4 is not owner-approved. Phase 3 remains conditionally accepted for local development only. Preserve the explicitly enabled development identity, isolated signed OIDC tests and all production authentication/security requirements. Do not configure deferred external identity providers, purchase services or enable billing. Phase 5 is not authorized.

Review [implementation report](phases/phase-04/IMPLEMENTATION_REPORT.md), [acceptance](phases/phase-04/ACCEPTANCE.md) and [runtime screenshots/walkthrough](phases/phase-04/SCREENSHOT_INDEX.md).

Implementation scope and the reconciliation of the master specification's additional homepage requirements are recorded in [Phase 4 architecture](phases/phase-04/ARCHITECTURE_AND_SCOPE.md). External identity remains mandatory and unverified under the [pre-production release gate](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Earlier statements awaiting the Phase 4 prompt are historical.

## Historical Phase 3 authorization — 11 December 2026

**Phase 3: CONDITIONALLY ACCEPTED FOR LOCAL DEVELOPMENT PROGRESSION ONLY. External authentication verification remains outstanding. Phase 4 awaits a separate implementation prompt.**

See [owner decision](phases/phase-03/DEVELOPMENT_ACCEPTANCE.md) and the [mandatory pre-production release checklist](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Auth0, GitHub OAuth, Google OAuth, passwordless email, recovery and external abuse protection are deferred to that gate and remain unverified. Preserve production OIDC/security requirements and the [Auth0 guide](phases/phase-03/AUTH0_SETUP.md). Do not configure external providers now. Earlier phase-status records below are historical.

Document the following roadmap permanently.

## Milestone 1 — Foundation

Phase 0: Repository Audit and Migration Strategy.

Phase 1: Shared Architecture and AI Foundation.

Phase 2: Visual Design System and 3D Graphics Engine.

## Milestone 2 — Product Entry Experience

Phase 3: Landing Page, Login and Registration. **Conditionally accepted for local development progression only**; external authentication verification is deferred to the mandatory release gate.

Phase 4: Homepage and Project Management. **Authorized; implementation and verification in progress.**

Phase 5: Project Import and Intelligent Analysis.

## Milestone 3 — Project Understanding

Phase 6: Project Overview and AI Project Understanding.

Phase 7: Smart Project X-Ray.

Phase 8: Smart Code Explorer.

Phase 9: AI Voice Project Guide.

## Milestone 4 — Execution and Validation

Phase 10: Private Deployment Preview.

Phase 11: AI User Testing Lab.

Phase 12: Backend Testing Lab.

Phase 13: AI Project Insights and Cross-Feature Inference.

## Milestone 5 — Evolution and Completion

Phase 14: Project Evolution and Revalidation.

Phase 15: Release Readiness and Improvement Lifecycle. Close the deferred mandatory [external authentication release gate](PRE_PRODUCTION_RELEASE_CHECKLIST.md) at pre-production readiness before deployment.

Phase 16: Complete Product Refinement and Optimization.

Phase 17: Final Engineering Validation and Documentation. Reverify the external authentication release evidence against the release configuration and exact commit; conditional local-development approval is insufficient for release.

The roadmap may be adjusted only through documented technical justification and product-owner approval.

Do not silently remove approved capabilities.

At the original roadmap baseline, only Phase 0 was authorized. See the current phase authorization above for subsequent owner decisions.

## Mandatory review workflow

1. Discuss functionality.
2. Review original visual concepts where applicable.
3. Discuss frontend, backend, database and AI architecture.
4. Incorporate product-owner feedback.
5. Obtain specification approval.
6. Receive a phase-specific implementation prompt.
7. Implement only the authorized phase.
8. Run and demonstrate the actual product.
9. Review screenshots, functionality and engineering evidence.
10. Correct identified problems.
11. Verify tests, security, performance, documentation and Git.
12. Obtain final product-owner approval before beginning the next phase.

Each applicable phase is a complete vertical slice: frontend, backend, AI, database, APIs, feature integration, graphics, animation, security, performance, accessibility, tests, browser evidence, documentation and Git/CI. No whole-backend-first implementation and no fake UI integrations. Each phase updates stable requirement IDs, evidence, progress, risks, decisions and handoff. Unverified behavior remains explicitly unverified.

Phase 0 ends with audit review. [Phase 1 prerequisites](phases/phase-00/PHASE_01_PREREQUISITES.md) are planning only. Phase 2 must review original concepts before final visual identity approval. Later changes to phase ordering require documented justification and product-owner approval.

## Mandatory frontend quality enforcement in all 18 phases

The [Frontend Quality Standard](FRONTEND_QUALITY_STANDARD.md) applies to Phases 0–17. Phase 0 documents the standard and audits available skills/graphical infrastructure only. Phase 1's applicable frontend slice and every later user-facing phase must include and complete the [frontend quality acceptance template](phases/FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md) in its own phase documentation, with a link to the standard. Phase 2 remains the original visual-concept/design-system approval stage; this does not excuse generic or unverified UI in other authorized slices.

Before implementation: review approved concepts, study feature-relevant mandatory references, discover/read applicable installed skills, and justify dependencies/licenses/compatibility/performance. Before frontend completion: demonstrate actual backend/AI integration, local browser operation, important-screen screenshots, meaningful animations/interactions, desktop/responsive layouts, accessibility/reduced-motion alternatives, measured graphical performance and corrected defects. Final visual approval belongs to the owner. A build or automated test pass alone cannot close this gate. No library, graphic or frontend feature is implemented in Phase 0.

The final correction review accepts selective migration/V2 as the foundation **in principle**, with final Phase 0 approval still pending. Its narrow authorization permits enabling the existing V3 CI trigger and completing policy/skill/hardware documentation only. Follow the standard's 13-step design workflow and feature-specific outcomes in future approved phases; no Phase 1 architecture, model adapter, rendering component or data migration is authorized by these corrections.


## Phase 2 approval and Phase 3 authorization

On 11 December 2026 the product owner approved Phase 2 at commit 607576b8a4ef6168bc8cbdbd3d378fa02243a8cd and explicitly authorized Phase 3. Earlier Phase 0-only authorization statements above are historical. Phase 3 follows the master specification's unified GitHub-first, Google and passwordless email entry requirements. Phase 4 remains gated. Phase 3 implementation and external provider configuration are tracked separately.


## Phase 3 implementation and configuration gate

See [Phase 3 implementation report](phases/phase-03/IMPLEMENTATION_REPORT.md), [acceptance](phases/phase-03/ACCEPTANCE.md), [Auth0 setup](phases/phase-03/AUTH0_SETUP.md) and [runtime evidence](phases/phase-03/SCREENSHOT_INDEX.md). Auth0 is selected, existing OIDC/session/tenant architecture retained. Local signed-provider and real application journeys pass. The owner has conditionally accepted local development progression; external GitHub/Google/passwordless email verification is deferred and mandatory before release. Full production authentication approval remains outstanding. Exact published SHA/CI is reported separately after delivery verification. Phase 4 has not started. Apply the permanent [frontend standard](FRONTEND_QUALITY_STANDARD.md) and an acceptance checklist to every future user-facing phase.
