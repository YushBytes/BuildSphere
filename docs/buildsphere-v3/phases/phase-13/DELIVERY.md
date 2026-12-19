# Phase 13 — AI Project Insights

Engineering candidate from `baa6532ee9fb48787bbd1e491d36581cd9f63d13`, branch `feature/buildsphere-v3`. Phase 12 is eligible for conditional development acceptance. Owner approval is separate. Phase 14 is not started.

## Integrated delivery

Insights captures a private, immutable-version review of source declarations/analysis, owner-scoped browser and API experiments, current preview state and explicitly requested redacted logs, verified Quality reports/findings and explicitly linked Recovery diagnoses. Three persisted tables separate review snapshots, stable owner/project finding identities and per-review occurrences. Semantic expectation fingerprints deduplicate comparable observations; passing counter-evidence is retained as contradictory rather than erased. Different runtime instances are never treated as the same disposable state.

The original evidence workbench combines prioritized concerns, an interactive relationship map, keyboard-accessible evidence inspection, cited local-AI explanations/project stories, objective-aware ordering, readiness and bounded version history. Every finding includes expected behavior, impact, uncertainty, affected resources/source, action, an external coding-agent prompt and revalidation context. Generated prompts are read-only; Insights never applies repairs. Native Backend/User Testing Lab handoffs pin versions and require fresh scope authorization before existing AI scenario generation and execution.

## Contracts and security

Project-scoped `/v1/projects/{id}/insights`: `POST /reviews`, `GET /reviews`, `GET /reviews/{review}`, integrity-checked `GET .../evidence/{evidence}`, `POST .../story`, `POST .../findings/{finding}/interpret`, read-only `GET .../improvement`, `GET .../native-context`, and `GET /findings/{finding}/history`. All require project membership and the capture owner. Private responses disable caching. Capture and inference have bounded admission; model requests re-check live membership and require the approved digest-pinned local model. Schema validation restricts citations to supplied evidence. Unavailable models/proofs fail explicitly and retained observations remain available.

Browser observations now retain a structured JSON companion with the original screenshot proof; older screenshot-only records are excluded from verified correlation. Source bytes, retained HTTP records and artifacts are checked against immutable/version/project identity. Relationships describe exact declarations, observed resources, recorded runtime IDs or explicit Quality/Recovery references; they are not internal traces or verified causal chains.

Budgets: 160 total/32 per-feature retained evidence records, 48 inspected browser/API candidates, 16 Quality runs/48 candidate findings, 40 prioritized finding groups, 240 map associations, 30 history entries and four facts per model synthesis. Coverage reports missing/partial evidence. Logs are opt-in, bounded and redacted. No new egress, imported execution, automatic source mutation or credential authority is introduced.

## Design research and available skills

Research preceded implementation: [Linear](https://linear.app/) contextual workbench hierarchy; [CodeCharta](https://codecharta.com/) source-grounded maps; [Lusion](https://lusion.co/) focal composition; [Spline](https://spline.design/) meaningful selected-state feedback. [React Bits](https://reactbits.dev/), [Aceternity](https://ui.aceternity.com/), [Magic UI](https://magicui.design/), [Motion accessibility](https://motion.dev/docs/react-accessibility), [GSAP](https://gsap.com/), [Three.js](https://threejs.org/) and [R3F scaling](https://r3f.docs.pmnd.rs/advanced/scaling-performance) were evaluated. Native HTML/SVG/CSS and the existing Manrope/graphite/teal system best fit these actual evidence associations; no overlapping library, proprietary assets, paid graphics service or decorative 3D was adopted. Awwwards fetch was unavailable; no successful new review claimed. 21st knowledge-graph/interactive-log search informed evaluation; returned component code was not used.

Installed catalog includes frontend-design/frontend/UI engineering, UI/UX, accessibility, browser automation, performance, image generation and Figma shader/3D/motion guidance. Relevant **frontend-design** and **security-and-hardening** instructions were read/applied: focal evidence hierarchy, keyboard alternatives, reduced motion, explicit trust boundaries and integrity verification. Next.js installed directive documentation was read. No unavailable skill or unused image-generation/3D skill is claimed as used. No dependency added; existing React/Next, SQLAlchemy/Alembic, artifact storage, Ollama, gVisor and Playwright are reused under their existing licenses.

## Acceptance evidence

Verification is in progress; no hosted or runtime result is claimed by this candidate document. The real-runtime browser test imports an owned Flask application, exercises actual HTTP pass/fail states and an independently isolated browser expectation, approves real Quality checks, captures source/runtime logs and calls the actual local model. Unit fixtures explicitly identify synthetic data and are not runtime proof. Final acceptance counts, screenshots, timings and publication receipt will replace this paragraph after verification.

Frontend acceptance checklist: [ ] actual backend integration; [ ] desktop/tablet/mobile; [ ] keyboard and reduced motion; [ ] automated accessibility; [ ] actual screenshots; [ ] measured performance; [ ] inspected visual defects. Product-owner visual approval remains pending.

## Preserved limits and release gates

External API/customer website verification is unauthorized and outstanding. Auth0/GitHub/Google/passwordless/recovery/abuse protection, release-host gVisor/secrets/capacity, retention/erasure, human accessibility/physical-device checks, native redistribution licensing and product-owner approval remain open. The intermittent PID-exhaustion collection failure remains an explicit release gate; a passing retry is not sustained recovery proof.

Windows does not supply runsc; imported applications must fail closed there. Actual execution verification requires the existing Linux gVisor host. Correlation is bounded and historical, not a universal root-cause engine. Static impact remains uncertain; browser/API disposable state can differ. Readiness has no artificial score and never certifies release. Full evolution, resolution lifecycle and automatic revalidation belong to Phase 14 and are not implemented here.
