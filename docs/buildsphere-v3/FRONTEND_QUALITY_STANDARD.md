# Mandatory global frontend design and graphical quality standard

**Approved product-owner policy, 2026-12-10. Applies to all 18 phases, Phase 0 through Phase 17.** This supplements the [master specification](MASTER_PRODUCT_SPECIFICATION.md), [design system](DESIGN_SYSTEM.md), [free-first policy](FREE_FIRST_POLICY.md) and [phase approval workflow](IMPLEMENTATION_ROADMAP.md). It does not authorize the next phase or any frontend implementation during Phase 0.

## 1. Design quality

BuildSphere 3.0 must deliver a premium, immersive, high-fidelity graphical experience. The product owner explicitly prioritizes graphical quality, meaningful interactions, cinematic animation and immersive software visualization.

Do not produce a generic AI-generated SaaS dashboard, conventional administrative interface, basic card-based layout or text-heavy frontend. Graphics must communicate actual software structure, functionality, evidence and user objectives. Clear source viewing, readable text and functional controls remain necessary; graphics must help users understand and validate their work.

## 2. Mandatory design research

Before implementing any user-facing feature, study feature-relevant design patterns, interactions, graphical techniques and implementation approaches from this mandatory reference set:

| Reference | Research focus to evaluate for the current feature |
|---|---|
| [Lusion](https://lusion.co) | Immersive composition, lighting, transitions and purposeful creative interaction |
| [Spline](https://spline.design) | Spatial interaction, object feedback, camera behavior and accessible alternatives |
| [CodeCharta](https://codecharta.com) | Meaningful software mapping, metrics, navigation and repository-driven visualization |
| [Linear](https://linear.app) | Interaction clarity, hierarchy, responsiveness and coherent product detail |
| [Awwwards](https://awwwards.com) | Relevant creative web techniques; assess usability and performance rather than copying award-site effects |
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

The product-owner policy and approved project requirements take precedence over skill defaults. A skill must not force a generic template, static-only architecture that breaks real authentication/API integration, decorative fake data, removal of uncertainty/evidence labels, unapproved palette changes or an unauthorized phase. Resolve conflicts explicitly in the phase decision log. Image-based concepts are design references, never runtime evidence or functioning architecture. Image-generation and image-to-code workflows are not triggered by this documentation-only Phase 0 task.

The current inventory and actual usage record are in [the Phase 0 frontend quality audit](phases/phase-00/FRONTEND_QUALITY_AUDIT.md).

## 4. Visual implementation requirements

Evaluate appropriate free-first technologies, including Three.js, React Three Fiber, Drei, GLSL shaders, GSAP, Motion, React Bits, Aceternity UI, Magic UI, React Postprocessing and suitable alternatives. This is an evaluation requirement, not an instruction to install them all.

Before adoption, record exact versions/revisions, licenses for code and assets, framework/runtime compatibility, maintenance evidence, measured or testable performance implications, purpose, alternatives and overlap with existing tools. Do not unnecessarily install overlapping rendering, animation or component libraries. Retain required license notices; free access or an open repository does not establish unrestricted reuse rights.

Use actual project data to drive graphical experiences. Implement meaningful interactions, cinematic transitions, spatial depth, animated pathways, lighting, camera navigation and contextual visual feedback wherever appropriate. Tie objects, relationships, states and movements to validated project/version evidence and real backend/AI capabilities. Clearly distinguish source-confirmed, observed, tested and inferred pathways. Decorative graphics cannot substitute for functional intelligence; model output cannot invent architecture or become arbitrary executable visualization code.

## 5. Design approval and verification workflow

Every applicable phase must:

1. Review the product owner's approved visual concepts and identify the feature's intended graphical behavior.
2. Research appropriate references and relevant installed skills before implementation; record decisions and gaps.
3. Obtain the phase approvals required by the roadmap, then implement the approved graphical direction.
4. Connect the interface to actual backend and AI functionality; show honest unavailable, partial and failure states.
5. Run the application locally using safe isolated development data and inspect it in an actual browser.
6. Capture sanitized screenshots of important screens, with route, viewport, configuration, project/version and commit context.
7. Test animations and interactions, including selection, camera/navigation synchronization, transitions, interruption and relevant loading/error states.
8. Review desktop and responsive layouts, keyboard/focus behavior, reduced motion and accessible alternatives.
9. Measure graphical performance on documented hardware, browser, viewport, quality profile and representative actual-data workloads.
10. Identify and correct visual defects, then repeat the affected checks and retain evidence of unresolved limitations.
11. Provide actual screenshots and verification evidence for review, including failed, blocked or unexecuted checks.
12. Obtain final product-owner visual approval before declaring the phase visually approved and proceeding under the roadmap.

Compilation or successful automated tests alone cannot establish frontend completion. A screenshot alone cannot establish interaction quality, working AI/backend integration, accessibility or measured performance. Simulated API tests and generated concepts must remain labelled and separate from actual service evidence. Final visual approval belongs to the product owner.

## 6. Prohibited shortcuts

Do not introduce generic administrative dashboards, excessive rectangular cards, repetitive statistics panels, unnecessary text-heavy interfaces, fake 3D architecture, hardcoded AI outputs presented as real, decorative animations without purpose, default component-library styling as the final design, placeholder interfaces presented as complete, or mandatory paid graphics services.

Maintain accessibility, readable source code and clear functional controls. Do not hide warnings about missing evidence or replace truthful capability states with convincing-looking fictional output. Technical infrastructure reuse does not constitute approval of the legacy visual experience.

## 7. Performance and accessibility

Use appropriate GPU optimization, instancing, level of detail, adaptive rendering, asset optimization, lazy loading, shader optimization and resource management. Limit unnecessary rendering work and context count, handle context loss, dispose GPU resources/listeners, and measure behavior across navigation and repeated scene mounting. Account for GPU/VRAM contention with local inference and preview/browser workloads.

Provide reduced-motion support and accessible alternatives, including meaningful keyboard/screen-reader navigation and appropriate 2D representations. Do not unnecessarily downgrade the graphical experience. Adaptive quality and fallbacks must preserve product meaning and approved visual intent; document their triggers and tradeoffs rather than silently making a low-quality default.

Measure actual performance before claiming a target is achieved. Record frame-time distributions or another justified rendering measure, interaction responsiveness, loading cost, memory/resource use, scene size, test duration, hardware, browser, viewport and quality settings. Agree feature-specific targets during phase approval. Label estimates, unavailable measurements and software-rendered/headless results; never infer physical-GPU performance from API availability. Do not promise 60 FPS without measured evidence.

## 8. Permanent enforcement

This policy is mandatory across Phases 0–17. Every future user-facing phase must reference it and include the [frontend quality acceptance checklist](phases/FRONTEND_QUALITY_ACCEPTANCE_TEMPLATE.md) in its own phase documentation. Complete checklist records with PASS, PARTIAL, BLOCKED, FAIL or NOT APPLICABLE, supporting evidence, defects/limitations and owner approval status. A non-applicable item needs a feature-specific explanation; do not exempt a user-facing vertical slice merely by calling it backend work.

The master specification, design system, roadmap, next-session handoff and applicable phase prerequisites must link this standard. Future phase plans, implementation reports and completion reviews must carry it forward. Track requirements with the appended `BS3-FQ-*` identifiers in the [permanent traceability matrix](phases/phase-00/REQUIREMENTS_TRACEABILITY_MATRIX.md); retain all earlier IDs.

**Phase 0 boundary:** audit available skills and existing graphical infrastructure, document this policy, its references, acceptance template and limitations. Do not begin frontend implementation, generate graphical components, adopt libraries or claim new visual/performance completion during Phase 0. Phase 2's original visual concepts and all later owner approvals remain pending.
