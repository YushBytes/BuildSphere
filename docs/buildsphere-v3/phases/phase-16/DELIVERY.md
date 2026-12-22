# Phase 16 refinement checkpoint

Baseline `35d5f7fe2bdee3c09c850682123fa95f0ef530f1` on `feature/buildsphere-v3`. Engineering and visual approval for Phase 16 remain open. The [release checklist](../../PRE_PRODUCTION_RELEASE_CHECKLIST.md) still governs production.

| Surface | Change and evidence |
|---|---|
| Landing | Updated product narrative to describe the existing import, evidence, preview, testing and version workflows. Existing interactive public demonstration remains available. |
| Home and project library | Kept the persisted portfolio and resume flow. Resume excludes archived entries and deduplicates the recent and library results in one pass. Baseline and shell candidate ran the create-and-open journey in desktop and mobile Chromium with captured API responses. |
| Project overview | Timeline comes before project metadata and decisions. The route directory lives in the shell so the overview can focus on the project and its evidence. |
| Acquisition, Understanding, Learning and Code Explorer | Reachable under Understand with the existing project IDs and route contracts. Individual visual and native workflow review remains open. |
| X-Ray | Selection updates at most two instance colors. Hover picking is limited to one raycast per animation frame and clears on pointer exit. Teardown releases instanced mesh resources. The three primary modes and data contracts are preserved. Hardware/GPU comparison remains open. |
| Voice, Preview and Testing Labs | Existing assistant entry and runtime routes remain available. Preview and both labs share Run & test. Native voice and runtime route review remains open. |
| Insights and Evolution | Existing feature routes remain available under Improve. Feature-level walkthrough and visual acceptance remain open. |
| Readiness, Settings, Privacy and platform tools | Existing routes remain addressable. Operational and release tools are available under Release & operate. No release gate or retention policy was changed. |

The prior guided sidebar showed a fixed subset and could hide Preview, the testing labs, Insights and Evolution. Guided navigation now exposes all four project objectives, opening the active one. The Professional preference expands the complete directory. Search is available across viewport sizes, indexes authorized workspace project names, and uses a native modal for keyboard isolation, Escape and focus return. Desktop and mobile Chromium checks exercised search, focus return and the Preview destination with captured API responses.

The shared graphite and teal tokens remain in use. The project grouping draws on [Linear's project navigation](https://linear.app/docs/projects) and the graph work retains [CodeCharta's contextual exploration model](https://codecharta.com/docs/visualization/user-controls/explore/) as a reference. Earlier visual research is recorded in [the design system](../../DESIGN_SYSTEM.md). The installed frontend design guidance informed hierarchy and progressive disclosure. Existing Three.js and native controls were reused without adding graphics, animation or component packages.

## Completion checklist

- [x] Retain the verified landing, navigation, project entry, acquisition and revision improvements and the existing X-Ray rendering and accessible alternatives. Reuse the baseline landing measurements and responsive captures.
- [ ] Complete the remaining surface-level treatment and review Understanding, Learning, Code, Voice, Preview, both Testing Labs, Insights, Evolution, Readiness, Settings, Privacy and legacy tools on desktop, tablet and mobile.
- [ ] Execute Preview, grounded AI diagnosis, Browser Testing and Backend Testing for one running source version in one browser session. Preserve target approval and confirm cleanup.
- [ ] Measure representative graph and workspace rendering, interaction and AI response/cancellation under comparable conditions. Report hardware elapsed frames separately from GPU execution time.
- [ ] Reproduce and diagnose the gVisor thread-exhaustion failure with the existing assertions and limits. Preserve the unresolved operational release gate.
- [ ] Complete integrated regression checks and verify all seven hosted jobs on the exact final remote commit. Consolidate evidence and leave owner acceptance open.

## Continued product refinement

The landing page uses a public source trace as its primary interaction. The trace resolves stored call edges and shows their public source excerpt. Its 3D view loads on demand. The responsive ink-and-teal layout is scoped to the landing page. The project entry panel links into Understanding, X-Ray and Code Explorer with the recorded analysis identity. Readiness surfaces critical check titles and links to their evidence and the privacy workflow. X-Ray indexes impact findings by path without counting duplicate evidence locations within a finding.

Desktop and mobile Chromium exercised the public sample call trace and accessibility, home/project creation, the tablet workspace layout, and X-Ray modes and cold loading. This is browser evidence with captured API responses. A full integrated single-session walkthrough, individual surfaces beyond this refinement, comparable browser/GPU timings and owner acceptance remain open.

The local integrated route walkthrough used an actual archive import, worker, SQLite database and one authenticated browser session. Fourteen routes loaded with HTTP 200, spanning entry, source exploration, testing, preview, improvement, readiness and privacy. The local run established route continuity and exposed the actual unavailable states for this configuration. It did not execute preview or test workloads or verify external services.

Five fresh headless Chromium 159 contexts per production build at 1440×900, DPR 1 and reduced motion loaded 18 scripts totaling 1,356,143 decoded bytes at baseline and 17 totaling 746,743 bytes after the landing change. Initial WebGL canvases went from one to zero. The optional view still rendered using SwiftShader in this environment. Median measured interaction time for selecting the sample function and seeing its source was 234 ms before and 34 ms after. Median DOMContentLoaded was 25 ms before and 86 ms after, with a wide spread in the five baseline runs. These sequential loopback samples characterize this browser and landing scenario. Hardware GPU performance, sustained rendering and production latency remain unverified.

## Preview handoff and hardened runtime follow-up

A running Preview now links directly to both applicable testing workflows. The hosted browser check follows those links after a real preview interaction and runtime diagnosis, verifies that the labs see the same running source version, then returns to the preview and verifies cleanup. Starting either lab still requires its existing review and authorization.

The [earlier hardened job](https://github.com/YushBytes/BuildSphere/actions/runs/50809182223/job/156802780720) recorded a gVisor Go runtime panic, `newosproc` with `errno=11`, while the PID-limit probe produced no archive. This is consistent with gVisor sharing the host PID limit between runtime threads and workload tasks. Docker result collection now drains both pipes and records only bounded diagnostics metadata, so a verbose CLI error cannot block collection or be retained as project output. A local regression test verifies the pipe behavior. This change cannot recover a Sentry process that has already panicked. The sustained PID-exhaustion release gate remains open. Isolation flags, resource budgets and probe assertions are preserved. [gVisor resource model](https://gvisor.dev/docs/architecture_guide/resources/)

Project overview replaces the equal-weight stage cards with a recommendation and a compact evidence rail. Source acquisition exposes direct entry points for import, analysis and history. Its Understanding link now carries both immutable snapshot and analysis identity. Evolution displays the exact comparison pair with source links and retains the independent version selectors. These changes use existing project evidence, preserve prior routes and add no dependencies.

Understanding and Learning carry the source version, analysis and selected topic into related tools. The Voice Guide places the current source and playback state beside its audio visualization and keeps less-frequent controls in a disclosure. Testing Labs link between browser and API evidence for a running private preview. The privacy inventory presents countable database records with a separate explanation of maintenance checks.

The continuous hosted scenario uses one private preview for runtime diagnosis, AI-assisted browser testing, a disposable form submission, and a read-only backend assertion on the saved value. It records the API result and verifies that the preview stops. The local Docker host has no gVisor runtime. The hosted runner is required to execute this exact isolation and PID coverage.

## Visual audit and route acceptance

The audit compares Chrome at 1440×960, 820×1000, and 390×844 on the same disposable imported source and local API. It includes actual loaded, empty, and unavailable states. Hosted runtime evidence remains distinct from local screenshots. The audit found that Settings policy JSON expanded the document to 1,079 px at 820 px and 825 px at 390 px. Settings now constrains its code panes. Tablet navigation uses the existing keyboard-managed drawer so the workspace receives the available width. Passive Preview fits the emulated viewport to the canvas at phone widths and links directly to import when there is no source.

| Routes | Acceptance checks |
|---|---|
| Landing, home, project library and overview | Public source trace, project entry, resume, navigation and responsive hierarchy |
| Acquisition, Understanding and Learning | Source identity, context handoffs, evidence and empty states |
| X-Ray and Code Explorer | Hardware-rendered scene, scoped source, selection and accessible alternatives |
| Voice Guide | Source context, text and playback controls. Physical capture and listening remain external checks |
| Preview, Browser Testing and Backend Testing | Responsive layout, target scope and continuous private-preview evidence |
| Insights and Evolution | Evidence review, empty states, version and comparison context |
| Readiness, Settings and Privacy | Release evidence, constrained policy panes, confirmation and erasure receipts |

The original [continuous walkthrough](https://github.com/YushBytes/BuildSphere/actions/runs/50876633425/artifacts/17472495912) records successful Browser and Backend Testing on a single source version. The release checklist still governs real provider, operational recovery and production readiness. Product-owner approval is outstanding.

The corrected Settings and Preview build loaded 48 route/viewport combinations with HTTP 200 and no document overflow. The X-Ray entity benchmark used the same source and pointer-drag sequence on the Radeon hardware renderer. It drew 140 entities in Balanced and 200 in Cinematic, with p95 browser frame intervals of 16.8–16.9 ms across all six runs. These are per-viewport frame-clock samples, with differing drawable pixel areas between viewport sizes. They do not establish GPU execution time or a general speedup. The continuous hosted scenario records click-to-visible AI diagnosis and click-to-persisted cancellation timings.

See [Phase 16.1 visual identity](VISUAL_IDENTITY_REDESIGN.md) for the subsequent design direction.
