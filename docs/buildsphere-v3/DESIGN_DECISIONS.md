# Design decisions and approval ledger

## Phase 4 authorization and implementation — 11 December 2026

Phase 4 implementation and local verification evidence are prepared for product-owner review; final publication and exact-commit CI must be verified in the delivery handoff. Phase 4 is not owner-approved. Phase 3 remains conditionally accepted for local development only. Preserve the explicitly enabled development identity, isolated signed OIDC tests and all production authentication/security requirements. Do not configure deferred external identity providers, purchase services or enable billing. Phase 5 is not authorized.

Review [implementation report](phases/phase-04/IMPLEMENTATION_REPORT.md), [acceptance](phases/phase-04/ACCEPTANCE.md) and [runtime screenshots/walkthrough](phases/phase-04/SCREENSHOT_INDEX.md).

Implementation scope and the reconciliation of the master specification's additional homepage requirements are recorded in [Phase 4 architecture](phases/phase-04/ARCHITECTURE_AND_SCOPE.md). External identity remains mandatory and unverified under the [pre-production release gate](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Earlier statements awaiting the Phase 4 prompt are historical.

## Historical Phase 3 authorization — 11 December 2026

**Phase 3: CONDITIONALLY ACCEPTED FOR LOCAL DEVELOPMENT PROGRESSION ONLY. External authentication verification remains outstanding. Phase 4 awaits a separate implementation prompt.**

See [owner decision](phases/phase-03/DEVELOPMENT_ACCEPTANCE.md) and the [mandatory pre-production release checklist](PRE_PRODUCTION_RELEASE_CHECKLIST.md). Auth0, GitHub OAuth, Google OAuth, passwordless email, recovery and external abuse protection are deferred to that gate and remain unverified. Preserve production OIDC/security requirements and the [Auth0 guide](phases/phase-03/AUTH0_SETUP.md). Do not configure external providers now. Earlier phase-status records below are historical.

| ID | Decision | Status / evidence | Consequence |
|---|---|---|---|
| D-001 | BuildSphere is an AI Project Understanding & Validation Platform | Product-owner approved 16 parts | Exactly eight capabilities, seven enhancements, five intelligence capabilities, one guide |
| D-002 | Use 18 owner-reviewed vertical-slice phases | Approved roadmap | Only Phase 0 authorized; no automatic next-phase work |
| D-003 | Local/free-first development, no silent paid fallback | Approved policy | Preserve optional provider abstractions; do not use live keys now |
| D-004 | High-fidelity meaningful 3D plus accessible adaptive alternatives | Approved graphical direction; final style pending Phase 2 | No generic administrative replacement; no arbitrary invented architecture |
| D-005 | V3 audit branch from V2 `efc68739f46addb65833e4997012ea4c6cd9aabc` | Audit recommendation acted within explicit branch authorization | Keeps all main/V2 history; neither branch merged/changed |
| D-006 | Preserve internal isolation while simplifying account UI | Approved requirement; implementation proposal pending | Additive ownership migration and ambiguity review |
| D-007 | Reuse DB-backed Boom before adding a new queue service | Proposed Phase 1 choice | Must validate workload and owner approval before implementation |
| D-008 | Version-aware shared evidence and context | Approved requirement; proposed schema pending | Facts/inferences/unknowns never silently conflated |
| D-009 | Local quantized ~4B evaluation first, no quality promise | Proposed hardware-aware evaluation | No model download or benchmark in Phase 0 |
| D-010 | Keep CI unchanged in Phase 0 | Explicit task constraint; workflow push filter inspected | No green CI claim for unmatched V3 push; propose trigger change later |

No Phase 1 or Phase 2 technical/visual proposal in this ledger has final implementation approval. Record rationale, evidence, alternatives, owner/date and supersession for future changes. Legacy ADR-002/main-only workflow remains preserved; this task's explicit V3 branch instruction takes precedence.

## D-011 — mandatory frontend graphical quality policy

Approved by the product owner on 2026-12-10 for all 18 phases: [Frontend Quality Standard](FRONTEND_QUALITY_STANDARD.md). Preserve premium immersive graphics, meaningful real-data interaction and cinematic motion; require feature-relevant research, installed-skill discovery/usage evidence, justified free-first dependencies, actual browser verification, measured graphics performance and owner visual approval. Each future user-facing phase must include the acceptance checklist. Phase 0 may document/audit only; no frontend implementation or adoption follows from this decision. Existing skill defaults cannot override owner-approved concepts, evidence truthfulness or actual API/AI integration. Initial product requirement IDs remain stable, with `BS3-FQ-*` rows appended for the new policy.

## D-012 — authorized Phase 0 final corrections

The product owner accepted V2/selective migration in principle and explicitly authorized the minimum CI configuration change needed for feature/buildsphere-v3, superseding the original Phase 0 no-CI-change instruction for that line only. Commit `ee6b5200d2946e0ba2d7746493966fe89da92ebe` appends V3 to the existing workflow push branches; all seven jobs/security gates remain. Final correction work also expands the permanent frontend standard, records actual skill locations and existing model/disk/backend metadata, and preserves historical baselines. Final Phase 0 approval and Phase 1 authorization are still pending. No new model, dependency or product capability was adopted.


## D-013 — Owner-authorized accessibility exception

The owner authorized correcting the current sign-in contrast blocker after failed final-SHA CI. [Repair evidence and acceptance checklist](phases/phase-00/ACCESSIBILITY_REPAIR.md) supersede the earlier unresolved R-31 checkpoint: opacity interpolation was removed while translation and reduced-motion behavior remain. Local deterministic red/green checks passed after repair; exact final committed SHA requires independent hosted CI. This scoped exception does not start Phase 1 or grant final visual approval. Earlier baseline/failure records remain historical.


## Phase 1 shared intelligence

The Phase 1 map uses the actual adjacency graph, native controls and an integrated source inspector. The product owner retains approval of the final graphical direction. [Architecture decisions](phases/phase-01/ARCHITECTURE_DECISIONS.md)


## Phase 2 Observatory

Phase 2 delegated concept selection. Intelligence Observatory was selected for its clear source rail, distinct shapes and selective contrast, with district grouping adapted from the City concept. [Creative direction](phases/phase-02/CREATIVE_DIRECTION.md)


## Phase 2 approval and Phase 3 authorization

On 11 December 2026 the product owner approved Phase 2 at commit 607576b8a4ef6168bc8cbdbd3d378fa02243a8cd and explicitly authorized Phase 3. Earlier Phase 0-only authorization statements above are historical. Phase 3 follows the master specification's unified GitHub-first, Google and passwordless email entry requirements. Phase 4 remains gated. Phase 3 implementation and external provider configuration are tracked separately.


## Phase 3 implementation and configuration gate

See [Phase 3 implementation report](phases/phase-03/IMPLEMENTATION_REPORT.md), [acceptance](phases/phase-03/ACCEPTANCE.md), [Auth0 setup](phases/phase-03/AUTH0_SETUP.md) and [runtime evidence](phases/phase-03/SCREENSHOT_INDEX.md). Auth0 is selected, existing OIDC/session/tenant architecture retained. Local signed-provider and real application journeys pass. The owner has conditionally accepted local development progression; external GitHub/Google/passwordless email verification is deferred and mandatory before release. Full production authentication approval remains outstanding. Exact published SHA/CI is reported separately after delivery verification. Phase 4 has not started. Apply the permanent [frontend standard](FRONTEND_QUALITY_STANDARD.md) and an acceptance checklist to every future user-facing phase.
