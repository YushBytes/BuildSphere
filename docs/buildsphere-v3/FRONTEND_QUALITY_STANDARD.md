# Mandatory global frontend design and graphical quality standard

**Approved product-owner policy, 2026-12-10. Applies to all 18 phases, Phase 0 through Phase 17.** This supplements the [master specification](MASTER_PRODUCT_SPECIFICATION.md), [design system](DESIGN_SYSTEM.md), [free-first policy](FREE_FIRST_POLICY.md) and [phase approval workflow](IMPLEMENTATION_ROADMAP.md). It does not authorize the next phase or any frontend implementation during Phase 0.

## 1. Design quality

BuildSphere 3.0 must deliver a premium, immersive, high-fidelity graphical experience. The product owner explicitly prioritizes graphical quality, meaningful interactions, cinematic animation and immersive software visualization.

Core design philosophy: **CodeCharta software visualization + Lusion visual quality + Spline interactivity + BuildSphere AI intelligence.** Transform actual software structures into visual environments, with meaningful 3D, cinematic lighting, custom materials, purposeful animation, spatial depth, interactive pathways, contextual camera movement and evidence-driven visual feedback.

Do not produce a generic AI-generated SaaS dashboard, conventional administrative interface, basic card-based layout or text-heavy frontend. Graphics must communicate actual software structure, functionality, evidence and user objectives. Clear source viewing, readable text and functional controls remain necessary; graphics must help users understand and validate their work.

## 2. Mandatory design research

Before implementing any user-facing feature, study feature-relevant design patterns, interactions, graphical techniques and implementation approaches from this mandatory reference set:

| Reference | Research focus to evaluate for the current feature |
|---|---|
| [Lusion](https://lusion.co) | Immersive composition, lighting, transitions and purposeful creative interaction |
| [Spline](https://spline.design) | Spatial interaction, object feedback, camera behavior and accessible alternatives |
| [CodeCharta](https://codecharta.com) | Meaningful software mapping, metrics, navigation and repository-driven visualization |
| [Linear](https://linear.app) | Interaction clarity, hierarchy, responsiveness and coherent product detail |
| [Awwwards](https://www.awwwards.com/) | Relevant creative web techniques; assess usability and performance rather than copying award-site effects |
| [React Bits](https://reactbits.dev) | Appropriate interactive/motion techniques and the exact component license |
| [Aceternity UI](https://ui.aceternity.com) | Relevant motion and interaction patterns; avoid default final styling |
| [Magic UI](https://magicui.design) | Relevant animated controls and compositional techniques |
| [Motion](https://motion.dev) | State transitions, shared motion, accessibility and interruption behavior |
| [GSAP](https://gsap.com) | Timelines and cinematic sequencing where justified |
| [Three.js](https://threejs.org) | Real-time rendering, scene composition, lighting and GPU resource management |
| React Three Fiber | React scene lifecycle and integration; locate current official documentation when evaluating adoption |
| Relevant open-source creative frontend projects | Inspect real source, revision, license, maintenance, platform compatibility and implementation tradeoffs |

Use references as inspiration. Do not directly copy proprietary designs, code, signature effects or assets. Do not purchase subscriptions or make paid graphics services mandatory.

Each applicable phase must maintain a research ledger: feature/objective, reference and exact page/example or repository revision, review date, relevant technique, proposed original adaptation, license/assets considerations, accessibility and performance implications, and decision. Record a reason where a reference is not applicable to that feature; do not silently omit the reference set, substitute an unrelated mood board, or claim that recording a link means the source was studied. Research must precede implementation and remain relevant to the current feature. This Phase 0 update records the policy and available infrastructure only; it does not claim new research of every external reference site.

## 3. Mandatory skill discovery and utilization

Before each applicable phase, discover currently available Codex skills for frontend design, UI/UX, creative development, Three.js/WebGL, animation, browser automation, visual testing, accessibility, performance optimization and image generation. Read and apply the installed instructions relevant to the authorized work. Availability must be rechecked; a cached instruction file does not prove a connected tool or successful execution.

Keep a phase skill ledger with skill name, installed instruction source/version or hash, availability, instructions read, actual use, contribution, verification artifact and limitations. Separate **available**, **read for audit/planning**, **used for implementation**, **used for verification**, **not applicable**, **unavailable** and **blocked**. Never claim use of an unavailable skill or completion of a workflow that did not run. Discover first; do not install a new skill or dependency merely to make the ledger longer.

Do not install untrusted third-party skills without reviewing their source, requested permissions and licensing. The [installed frontend skill catalog](phases/phase-00/FRONTEND_SKILL_CATALOG.md) records verified instruction locations, purposes, future-use guidance and tool-availability limits. A skill file or package cache alone does not establish an available connector.

The product-owner policy and approved project requirements take precedence over skill defaults. A skill must not force a generic template, static-only architecture that breaks real authentication/API integration, decorative fake data, removal of uncertainty/evidence labels, unapproved palette changes or an unauthorized phase. Resolve conflicts explicitly in the phase decision log. Image-based concepts are design references, never runtime evidence or functioning architecture. Image-generation and image-to-code workflows are not triggered by this documentation-only Phase 0 task.

The current inventory and actual usage record are in [the Phase 0 frontend quality audit](phases/phase-00/FRONTEND_QUALITY_AUDIT.md).

## 4. Visual implementation requirements

Evaluate appropriate free-first technologies, including Three.js, React Three Fiber, Drei, GLSL shaders, React Postprocessing, GSAP, Motion, React Bits, Aceternity UI, Magic UI, shadcn/ui, Blender, ELK.js, Graphology, Web Workers, Web Audio API and suitable alternatives. This is an evaluation requirement, not an instruction to install them all.

Before adoption, record exact versions/revisions, licenses for code and assets, framework/runtime compatibility, maintenance evidence, measured or testable performance implications, purpose, alternatives and overlap with existing tools. Do not unnecessarily install overlapping rendering, animation or component libraries. Retain required license notices; free access or an open repository does not establish unrestricted reuse rights.

Use actual project data to drive graphical experiences. Implement meaningful interactions, cinematic transitions, spatial depth, animated pathways, lighting, camera navigation and contextual visual feedback wherever appropriate. Tie objects, relationships, states and movements to validated project/version evidence and real backend/AI capabilities. Clearly distinguish source-confirmed, observed, tested and inferred pathways. Decorative graphics cannot substitute for functional intelligence; model output cannot invent architecture or become arbitrary executable visualization code.

### Mandatory feature-specific visual outcomes

| Feature | Approved graphical requirement | Primary phase |
|---|---|---|
| Landing page | Cinematic interactive introduction and premium graphical environment | 3 |
| Homepage | Immersive intelligent project entry rather than an administrative dashboard | 4 |
| Project Understanding | Interactive software ecosystem and evidence-grounded AI-generated visual stories | 6 |
| Smart Project X-Ray | Actual software structures represented as meaningful interactive 3D environments | 7 |
| Smart Code Explorer | Functionality-centric source exploration, animated relationships and synchronized highlighting | 8 |
| AI Voice Guide | Real audio-reactive 3D orb with synchronized navigation and contextual explanations | 9 |
| AI User Testing | Actual browser sessions, simulated user representations, journey visualization and evidence-backed friction analysis | 11 |
| Backend Testing | Animated request pathways, service relationships and failure visualization | 12 |
| Launch Preview | Actual running applications in interactive device preview environments | 10 |
| AI Project Insights | Interactive evidence maps, affected components and diagnostic pathways | 13 |
| Project Evolution | Meaningful animated architecture and functionality changes across versions | 14 |

These are future implementation requirements, not claims of existing completion. Preserve version/evidence distinctions, label simulated personas, and never replace a running application, real test session or audio signal with a convincing placeholder.

## 5. Design approval and verification workflow

Every applicable phase must:

1. Review approved product requirements and the feature-specific visual outcomes.
2. Research relevant premium frontend references and applicable installed skills; record decisions and gaps before implementation.
3. Review original visual concepts approved by the product owner and obtain the roadmap's phase authorization.
4. Implement the approved graphical direction.
5. Integrate actual backend and AI functionality, with honest unavailable, partial and failure states.
6. Run the application locally using safe isolated development data.
7. Inspect actual browser behavior.
8. Capture sanitized screenshots with route, viewport, configuration, project/version and commit context.
9. Verify animations and interactions, including selection, synchronized camera/navigation, interruption, loading and failure states.
10. Measure graphical performance on documented hardware, browser, viewport, quality profile and representative actual-data workloads.
11. Review accessibility, keyboard/focus behavior, responsive layouts, reduced motion and alternatives.
12. Correct visual defects, repeat affected checks and provide actual screenshots/verification evidence, including unresolved limitations.
13. Obtain final product-owner visual approval before declaring the phase visually approved and proceeding under the roadmap.

Compilation or successful automated tests alone cannot establish frontend completion. A screenshot alone cannot establish interaction quality, working AI/backend integration, accessibility or measured performance. Simulated API tests and generated concepts must remain labelled and separate from actual service evidence. Final visual approval belongs to the product owner.

## 6. Prohibited shortcuts

Do not introduce generic administrative dashboards, excessive rectangular cards, repetitive statistics panels, unnecessary text-heavy interfaces, fake 3D architecture, hardcoded AI outputs presented as real, decorative animations without purpose, default component-library styling as the final design, placeholder interfaces presented as complete, or mandatory paid graphics services.

Maintain accessibility, readable source code and clear functional controls. Do not hide warnings about missing evidence or replace truthful capability states with convincing-looking fictional output. Technical infrastructure reuse does not constitute approval of the legacy visual experience.

## 7. Performance and accessibility

Use appropriate GPU optimization, instancing, level of detail, culling, adaptive rendering, asset optimization, lazy loading, shader optimization, workload scheduling and resource management. Limit unnecessary rendering work and context count, handle context loss, dispose GPU resources/listeners, and measure behavior across navigation and repeated scene mounting. Account for GPU/VRAM contention with local inference and preview/browser workloads. Current hardware constraints must inform optimization; they do not justify replacing the product with a generic dashboard.

Provide reduced-motion support and accessible alternatives, including meaningful keyboard/screen-reader navigation and appropriate 2D representations. Do not unnecessarily downgrade the graphical experience. Adaptive quality and fallbacks must preserve product meaning and approved visual intent; document their triggers and tradeoffs rather than silently making a low-quality default.

Measure actual performance before claiming a target is achieved. Record frame-time distributions or another justified rendering measure, interaction responsiveness, loading cost, memory/resource use, scene size, test duration, hardware, browser, viewport and quality settings. Agree feature-specific targets during phase approval. Label estimates, unavailable measurements and software-rendered/headless results; never infer physical-GPU performance from API availability. Do not promise 60 FPS without measured evidence.

## 8. Permanent enforcement

This policy is mandatory across Phases 0–17. Every future user-facing phase must reference it and include the [frontend quality acceptance checklist](phases/FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md) in its own phase documentation. Complete checklist records with PASS, PARTIAL, BLOCKED, FAIL or NOT APPLICABLE, supporting evidence, defects/limitations and owner approval status. A non-applicable item needs a feature-specific explanation; do not exempt a user-facing vertical slice merely by calling it backend work.

The master specification, design system, roadmap, next-session handoff and applicable phase prerequisites must link this standard. Future phase plans, implementation reports and completion reviews must carry it forward. Track requirements with the appended `BS3-FQ-*` identifiers in the [permanent traceability matrix](phases/phase-00/REQUIREMENTS_TRACEABILITY_MATRIX.md); retain all earlier IDs.

**Phase 0 boundary:** audit available skills and existing graphical infrastructure, document this policy, its references, acceptance template and limitations. Do not begin frontend implementation, generate graphical components, adopt libraries or claim new visual/performance completion during Phase 0. Phase 2's original visual concepts and all later owner approvals remain pending.


## Owner-authorized accessibility repair follow-up

The owner authorized correcting the current sign-in contrast blocker after failed final-SHA CI. [Repair evidence and acceptance checklist](phases/phase-00/ACCESSIBILITY_REPAIR.md) supersede the earlier unresolved R-31 checkpoint: opacity interpolation was removed while translation and reduced-motion behavior remain. Local deterministic red/green checks passed after repair; exact final committed SHA requires independent hosted CI. This scoped exception does not start Phase 1 or grant final visual approval. Earlier baseline/failure records remain historical.
