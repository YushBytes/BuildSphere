# Development comparison against main

Baseline: c66413a575650e04e872781b8c5165a35ada732a. Development: feature/buildsphere-v2. This comparison is maintained during implementation and must be refreshed against the final reviewed SHA.

## Product behavior

| Area | main baseline | Development behavior |
| --- | --- | --- |
| Home | Operational totals and system panels | Goal-first question, selected project, contextual conversation, suggested tasks and recent projects. Operational information remains at /overview. |
| Navigation | Full operational sidebar | Persisted Guided/Professional preference, active-workspace project validation, keyboard command palette and accessible mobile navigation. |
| Onboarding | Development identity/workspace setup | Objective selection, project-backed checklist and hide/resume controls. |
| Copilot | Shared provider and budget infrastructure | Private project/person history, durable asynchronous worker, metered source-grounded answers, typed read-only evidence search, cancellation, retry, source citations, history inclusion and scoped clearing, private paragraph streaming and confirmed read-only review actions. |
| Project lifecycle | Overview and linked operational systems | Eight revisitable stages with suggestions derived from recorded state, plus audited shared engineering decisions and preserved revisions. |
| Repository intelligence | Imports, snapshots, static reports and graph API | Bounded source reader, graph-to-source links, authorized snapshot comparison, paginated changes, bounded highlighted source diffs and extracted relationship evolution. |
| Project X-Ray | Accessible SVG graph, tables, search and traversal | Lazy instanced WebGL city, network, architecture, static-flow and impact views, plus paginated 3D snapshot changes. Existing accessible alternatives remain available. |
| Code workspace | Inventory and symbol metadata | Immutable source tabs, paginated path browsing, symbol-to-line navigation, source hashes, read-only syntax highlighting, Find, Copilot and X-Ray links. |
| Learning | Generated repository documentation | Graph-derived roadmap, explanation levels, extracted-edge questions, review progress, shared interview practice and evidence-based presentation with speaker-note export. |
| Agents | Catalog, execution and tool approvals | Scoped launch forms for eight supported agents, project evidence selectors, declared limits, idempotency and refreshing tool/action logs. |
| Workflow execution | Run/task tables and ordered events | Recorded dependency map, task selection, zoom, current attempts and bounded event display. |
| Workflow composition | Registered backend workflows and domain-specific start APIs | Visual selection of supported read-only review checks, persisted run input, worker execution, skipped unselected checks and verified report artifact. |
| Quality and health | Existing plans, findings, gate outcomes and sampled totals | Original checks and approvals retained. Unknown/partial dashboard and approval-source results are disclosed. Review composition summarizes actual static evidence without inventing readiness. |
| Recovery | Existing evidence, proposals, approvals and verification | Original digest-bound operations retained and reachable from the guided journey, operational review and quality context. |
| Sandbox | Existing isolation, plans, approvals and runtime execution | Existing hardened runtime and security checks retained. No new path executes repository code in the control plane. |
| Delivery | Existing exact-revision change sets, releases and deployment capabilities | Original approval boundaries retained. No deployment was performed during this work. |
| Bench | Versioned suites, results and comparisons | Original scoring preserved. Two SRS traceability failures reproduced and documented against unchanged thresholds. |
| Documentation | Existing architecture, operations and frontend documents | Persistent v2 audit, design strategy/system, API contracts, integration matrix, phase progress, CI/commit logs, verification reports, screenshots and this comparison. |

## Backend and security changes

New source and comparison operations authorize every snapshot and analysis against the selected project. Source reads are hash-verified, bounded and credential-screened. Copilot questions and model output pass the existing credential detector. Source text is reconstructed when needed rather than copied into saved turn metadata.

Copilot turns are personal within a project. The worker re-authorizes access, uses the shared usage ledger, releases read transactions during remote generation, checks cancellation and task fencing before writing, and settles interrupted requests through workflow completion hooks. Erasing a conversation preserves workflow/usage audit records and prevents reused request IDs from creating orphaned pending turns. Generic workflow cancellation cannot bypass Copilot ownership.

Review composition accepts three typed checks. It validates the project's completed analysis at submission and execution, re-authorizes the initiating person and fences report registration. It cannot accept arbitrary handlers, commands, deployments or approval decisions.

The additive Copilot-history migration preserves existing models and data. Dependencies are pinned in the lockfile. Browser bundle scans found no server-only code or credential values, and the frontend dependency audit reported zero vulnerabilities in the latest check.

## Verification evidence

The user-authorized live Gemini verification used both permitted provider attempts, reporting 2,619 input and 712 output tokens in aggregate. The second used authoritative numbered source lines to refine citation precision. It returned a source citation whose hash and path are recorded in LIVE_COPILOT_VERIFICATION.json. Both organization and project budgets cap the isolated review at two requests and 16,000 tokens. Pricing is unconfigured, so monetary cost is unknown.

Real repository acceptance imported 476 tracked source files (3,472,648 bytes) and recorded 3,718 nodes and 7,467 relationships. All five graph-based WebGL views, code exploration and learning passed against the real API and worker with no browser errors. A composed review produced the expected selected checks and verified report. Synthetic import measurements cover 40, 500 and 2,500 generated Python files. These are bounded acceptance and workload measurements, not a production capacity certification.

Local checks include 94 frontend tests, strict lint/type checks, production build, source/Copilot/workflow authorization regressions and desktop/mobile browser journeys with unchanged WCAG scans. Consult DEVELOPMENT_PROGRESS.md and CI_VERIFICATION_LOG.md for exact counts, SHA scope, skips and pending checks. The protected parser test was never run.

## Remaining scope and review gate

Copilot now supports metered provider streaming and private checked-paragraph updates. Arbitrary code-mutating Copilot tools, full-file Git patch generation, semantic rename matching and runtime tracing remain unsupported. Shared decision history and opt-in bounded project memory are implemented. Streaming adapter behavior is verified with SDK doubles and private transport checks; no additional live provider call was made after the approved allowance was exhausted. The review composer supports a bounded set of checks. Main has no same-environment performance comparison, so no relative speed claim is made. Existing SRS benchmark failures remain visible.

Before final handoff, complete the feasible remaining scope, refresh this comparison against the final development SHA, verify all seven CI jobs on that exact SHA, run the latest local application and create a draft pull request into main. Do not merge, delete the branch or deploy. Personal review and explicit merge approval remain the user's responsibility.

## New persistence and scale controls

The project_decisions migration is additive. Notes use exact UUID replay, credential validation, authorized optional analysis, audit identifiers and one successor per revision. Current AI memory is an explicit opt-in and capped at three non-superseded notes; personal conversation history remains separate. Graph search and literal directory filtering happen in SQL before bounding output, so users can reach nodes beyond the initial page. Browser selection history and directory breadcrumbs support revisiting context. Scene detail is adjustable between 150, 300 and 600 nodes.

## Final UX acceptance refinements

Large analyses begin with architecture-level inspection instead of a compressed thousands-node SVG. Real directory groups use a square footprint so buildings remain visible. Comparison results have bounded keyboard-focusable scroll regions. The project goal changes recommendations; imported-code exploration does not require inventing an idea. A seven-step product tour remembers completion, and the timeline orders actual audit/workflow timestamps with source links and partial-source disclosure. A tracked PowerShell launcher verifies ownership, preserves local data, uses a random in-memory API key, disables external AI and records its running branch/SHA.

The final comparison commit can be identified with git rev-parse HEAD and reviewed at origin/main...feature/buildsphere-v2. Exact final CI and PR identifiers are supplied in the review handoff, avoiding a self-referential SHA claim inside the committed report.

Architecture and file-symbol coverage are filtered server-side before bounds. This fixes a demonstrated omission: the general 2,000-node page contained zero of 79 table nodes, whereas the dedicated architecture query returns all 343 architecture nodes including every table. Selected-file symbol lookup likewise reaches nodes outside the general page.
