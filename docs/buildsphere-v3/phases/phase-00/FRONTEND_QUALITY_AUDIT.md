# Phase 0 frontend skills and graphical infrastructure audit

Policy addendum, 2026-12-10. Source checkpoint: `713f7d6282b58e7ede5083f3395b8d737c552d64`. Authority: [mandatory frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md). Scope is installed-skill discovery, source inspection and documentation only. No frontend code, library, asset, animation, scene or performance configuration was changed. No new rendering benchmark or external reference-site research is claimed for this addendum.

Final correction supplement: the [installed skill catalog](FRONTEND_SKILL_CATALOG.md) now records 13 verified actual instruction paths, their purposes, future-use guidance and availability limits. The dedicated policy was absent at the older `713f7d6` checkpoint and added in `37750e8`, not missing from current V3; current remote presence was verified through the GitHub Contents API. That historical difference does not authorize claiming a new UI implementation or rerunning visual approval.

## Available skills and actual usage

Discovery used the current session skill catalog and read-only searches of the local agent skills, system skills and bundled/plugin cache roots. Instruction presence was directly verified for the six skills below. [Inventory evidence](evidence/frontend-skill-inventory.json) records their SHA-256 instruction hashes; these identify the inspected instructions without committing machine-specific skill paths. Recheck availability in each future phase.

| Skill | Availability and scope | Actual use and contribution in this addendum |
|---|---|---|
| `find-skills` | Installed; instructions read | Used to structure discovery and distinguish installed instructions from unavailable capabilities. No ecosystem package installation/search CLI was needed for this installed-skill audit. |
| `design-taste-frontend` | Installed, tasteskill 2.5.1; instructions reviewed for policy applicability | Used for anti-template, visual verification, motion/accessibility and performance considerations. Its build, random design selection and finish-gate scripts were **not run**: no frontend was authorized. General house rules do not override approved BuildSphere concepts, truthful evidence labels or live application architecture. |
| `web-design-guidelines` | Installed; instructions reviewed | Used to identify the future accessibility/interface-review workflow. It requires fresh upstream guidelines for an actual UI compliance review; no fresh compliance review or pass is claimed here. |
| `playwright-cli` | Installed; instructions read in the preceding Phase 0 audit | Previously used for the existing Playwright verification workflow; those results remain in the baseline. No browser run was repeated for this documentation-only addendum. |
| `imagegen` | Installed system skill; generation/editing mode and scope instructions reviewed | Scope assessed only. No image-generation tool, API, CLI or generated asset was used. Relevant later only for authorized bitmap concepts/assets; not a replacement for functional scenes. |
| `image-to-code` | Installed; scope and image-first workflow reviewed | Scope assessed only; no image-first workflow executed. Any later relevant concept workflow must respect approved visuals, honest data, authorization and free-first constraints. |

Additional available catalog entries: `built-in-browser` and `chrome-browser` for their corresponding browser tools; `figma:figma-3d-transforms`, `figma:figma-shaders`, `figma:figma-use-motion`, `figma:figma-implement-motion`, `figma:figma-generate-design` and related Figma skills for applicable design-file tasks. Their instruction files are visible in local discovery, but their workflows and connected services were not used or validated in this addendum. Read their mandatory prerequisites only when invoking those workflows. A Figma shader/motion skill does not establish a working runtime Three.js shader or application animation.

No dedicated standalone Three.js/WebGL performance or accessibility-testing skill was identified in the current exposed catalog and targeted local search. This is a scoped discovery result, not a claim that none exists elsewhere. Use relevant design/verification guidance, real source and measured engineering checks; do not invent a skill name, claim use or install unreviewed tools to fill a category.

Instruction conflicts must be recorded before future use. For example, tasteskill's general palette/static-export/caption defaults cannot silently override owner-approved concepts, functional authenticated routes or required evidence/uncertainty labels. The owner-approved palette is still pending Phase 2; this audit selects no palette. Image-to-code's concept workflow is not authorization to generate visuals during Phase 0.

## Existing graphical and verification infrastructure

| Area | Actual evidence | Reuse assessment and limits |
|---|---|---|
| Framework and libraries | `web/package.json`: Next 16.5.0, React 19.3.1, TypeScript 5.9.3, Three 0.187.0, Tailwind 4.3.5 | Existing infrastructure, not a new adoption decision. React Three Fiber, Drei, Motion, GSAP, React Postprocessing, Aceternity UI and Magic UI are not direct declared dependencies; do not install all candidates. |
| WebGL scene | `web/src/components/xray/scene.tsx`: `WebGLRenderer`, `InstancedMesh`, shared box geometry/material, bounded nodes and relationships | Useful real-data scene foundation. Legacy internal city/network/architecture/flow/impact/changes options do not constitute the three approved V3 primary X-Ray modes. |
| Rendering work | `scene.tsx`: render on controls/resize/highlight and bounded camera animation; pixel ratio capped at 1.5; 150/300/600 node choices and 4,000 input relationships | Source-confirmed resource-conscious techniques, not measured V3 targets or fully automatic quality profiles. Current low-power/no-antialias initialization is a legacy choice; do not treat it as the permanent premium-quality default. |
| Interaction and motion | `scene.tsx`: OrbitControls, raycast selection, hover, reset/focus/fullscreen, camera interpolation, reduced-motion branch | Reusable interaction mechanics; cinematic sequencing, narration synchronization and feature-specific behavior still require approval and testing. |
| Lifecycle/fallback | `scene.tsx`: ResizeObserver, context-loss warning, animation cancellation, listener removal and geometry/material/renderer disposal | Useful controls; graph/node-table alternatives exist. Complete accessibility, LOD, quality adaptation and repeated-navigation resource behavior remain to be verified against the new standard. |
| Project code city | `web/src/components/xray/code-city.tsx`: SVG projection, 144-file bound, logarithmic byte-size heights, orbit/pan/zoom, keyboard-selectable buildings | Meaningful file mapping; it is SVG rather than a second WebGL renderer. Size is not inferred business importance. No premium V3 scene approval is implied. |
| Data provenance | `src/project_intel/graph.py`, models/source services; `web/src/lib/api/types.ts` and X-Ray pages | Actual snapshot/graph data and source references can be reused. Static or inferred paths must not be relabelled as observed runtime flow. |
| Lazy loading and source | X-Ray scene/source components use dynamic imports; CodeMirror source editor is read-only | Reusable loading/source mechanics. Bundle cost, navigation latency and memory must be measured per future feature. |
| Shared CSS motion | `web/src/app/globals.css`: entrance/hover/press transitions and reduced-motion media queries | Existing motion support; not an approved cinematic motion system or proof of all responsive/accessibility requirements. |
| React Bits component | `web/src/components/project-evidence.tsx` imports vendored SpotlightCard; local `vendor/react-bits/LICENSE.md` says **MIT + Commons Clause License Condition v1.0** | Preserve the exact notice and review the actual terms before further reuse. Do not describe this vendored license as plain MIT or infer rights for other current React Bits components. No legal compatibility conclusion is made here. |
| Testing tools | `web/package.json`, `web/e2e/app.spec.ts`: Vitest, Testing Library, Playwright, axe | Useful verification infrastructure. Fixture-intercepted tests, real-backend evidence, manual accessibility and measured graphical performance must remain separate. |

## Existing observations and missing evidence

The preceding Phase 0 [baseline](BASELINE_TEST_REPORT.md) recorded 94 frontend unit tests passed, 13 selected Edge E2E passed/1 skipped, and eight [actual screenshots](SCREENSHOT_INDEX.md) with 43 backend proxy responses and no page errors. Those are historical observations for this addendum's unchanged source, not newly executed results. Actual Three.js and SVG views rendered; browser WebGL2/WebGPU API/adapter availability does not prove physical GPU performance or meet a numerical frame-time target.

No feature-specific research ledger, new original concepts, cinematic lighting approval, full animation review, representative concurrent AI/graphics benchmark, or final owner visual approval is established by this policy update. Future phases must measure and verify them; compilation, a visible scene, an available skill or a passed unit suite cannot substitute.

## Phase 0 acceptance and future enforcement

| Item | Status | Evidence |
|---|---|---|
| Mandatory policy permanently documented | PASS | `FRONTEND_QUALITY_STANDARD.md`, all eight policy areas |
| Installed relevant skills audited and usage distinguished | PASS | Skill ledger and hashed inventory above; no unavailable-skill claims |
| Existing graphics/animation/verification infrastructure inspected | PASS | Source evidence table; limitations explicit |
| Permanent references and future phase checklist established | PASS | Master/design/roadmap/handoff/prerequisites, reusable phase template and traceability addendum |
| New frontend implementation, graphics packages or assets | NOT APPLICABLE | Explicitly prohibited in Phase 0; none introduced |
| New feature research, measured graphical targets or visual completion | NOT APPLICABLE | No feature implementation authorized; no new measurements or approval claimed |
| Future product-owner visual approval | NOT APPLICABLE | Must be obtained for applicable future phases; not self-approved here |

Every future user-facing phase must copy and complete the [acceptance template](../FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md), link the standard and retain its own research, skill, browser, screenshot, performance, defect and owner-review evidence. This documentation gate is not an automated runtime enforcement implementation. Overall Phase 0 verification limits and the stop-before-Phase-1 instruction remain unchanged.

Documentation verification: [policy validation evidence](evidence/frontend-policy-validation.json) records link/requirement/credential-pattern checks, preserved original IDs, unchanged protected-file hashes and an empty non-documentation diff. Prior baseline tests and graphical measurements were not rerun or relabelled for this documentation-only change.


## Authorized contrast repair follow-up

See [owner authorization, root cause, repeated browser checks and four reviewed screenshots](ACCESSIBILITY_REPAIR.md). This later scoped exception supersedes earlier no-frontend-change/unresolved-R-31 checkpoints; historical baseline results and requirement IDs remain unchanged. Final committed CI and owner visual approval are separate gates.
