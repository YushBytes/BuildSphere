# Phase 12 Backend Testing Lab

Engineering delivery candidate from `8c461fdcc8d71cb288667589da95feeb319e4f6b`, on `feature/buildsphere-v3` only. Actual private-runtime and browser acceptance is recorded below. Final publication requires the independent exact-commit receipt. Phase 11 is eligible for conditional development acceptance; Phase 12 owner approval and all inherited gates remain open. Phase 13 is not authorized or started.

## Design research and skill record

Research preceded frontend implementation. The approved Manrope/graphite/teal design system stays coherent. The original layout is a request pathway workspace: a discovery rail, measured request-to-contract lanes, and a contextual evidence inspector. Animated connectors indicate actual active execution only; reduced motion removes them. No invented database nodes, internal spans or decorative 3D.

| Reference reviewed | Feature-relevant decision |
|---|---|
| [Linear](https://linear.app/) | Workbench hierarchy and contextual detail; use selection to focus one measured request. |
| [CodeCharta](https://codecharta.com/) | Relationships need source evidence; distinguish source file/endpoint associations from runtime traces. |
| [Lusion](https://lusion.co/) | Strong focal composition; the request pathway is the focal surface rather than ornamental scenery. |
| [Spline](https://spline.design/) | Interactive state feedback informs selected pathway emphasis; no spatial objects without real semantic value. |
| [Awwwards](https://www.awwwards.com/) | Fetch unavailable during this phase; no successful new review or copied design claimed. |
| [React Bits](https://reactbits.dev/), [Aceternity](https://ui.aceternity.com/), [Magic UI](https://magicui.design/) | Reviewed interaction/effect catalogs; no effect justified installing overlapping libraries. |
| [Motion accessibility](https://motion.dev/docs/react-accessibility), [GSAP](https://gsap.com/) | Purposeful execution-state connectors, keyboard controls and reduced-motion CSS suffice. |
| [Three.js](https://threejs.org/), [R3F performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance) | Existing rendering infrastructure evaluated; 2D measured HTTP pathways need no GPU scene. |
| 21st API-workflow search | Returned marketing workflow components; rejected as unsuitable for a functional test workspace. No code or assets reused. |

Installed `frontend-design` and `security-and-hardening` instructions were read and applied; installed Next.js client-boundary guidance was read. Available accessibility-engineering, browser-testing-with-devtools, performance-optimization, frontend-ui-engineering and imagegen skills were audited from the session catalog; do not equate availability with use. Existing Playwright/axe provide browser verification. No image generation is needed. All references are inspiration, with no proprietary assets copied.

The new JSON Schema validator is jsonschema 4.26.0 (MIT, Python 3.12 compatible, maintained release reviewed on [PyPI](https://pypi.org/project/jsonschema/)). The supported schema subset excludes executable regex patterns, remote/cyclic references and combinatorial schemas. Existing HTTP, static analyzers, gVisor, managed secrets, artifact registry and Ollama are reused. Schemathesis/Hypothesis/Locust were evaluated as broader fuzz/load stacks; adding them would overlap the bounded reviewed scenarios and sequential controlled load runner used here. No paid service is required.

## Verification and release boundaries

Actual isolated backend and browser verification passed on the captured candidate; final publication is checked independently after committing this report. The product owner explicitly authorized isolated private previews and controlled API environments, and authorized no external API. External API verification remains a mandatory pending release gate. Production authentication/provider, privacy/erasure, native licensing, human accessibility and deployment-host security gates remain unchanged.

## Integrated capability and contracts

The project navigation opens `/projects/{projectId}/backend-testing`. The discovery rail accepts an immutable source version and/or an explicitly authorized OpenAPI document. The central workspace reviews a real local-AI proposal or an editable manual scenario, pins the target authorization and plan hash, executes approved requests, and exposes measured request/response assertions. A selected request links its static source association to Code Explorer; a ready source analysis links to X-Ray. The relationships represent source declarations and actual HTTP exchanges, not invented internal traces. No Phase 13 interface is implemented.

The existing authenticated same-origin proxy forwards the following project-scoped API contract; application scripts are never evaluated in the trusted browser:

| Operation | Contract |
|---|---|
| `POST /v1/projects/{id}/backend-testing/discover` | Optional immutable `version_id`, authorized JSON/YAML `specification`; bounded source declarations and declared contracts. OpenAPI servers do not grant network authority. |
| `POST .../runs` | Explicit target grant, goal, optional reviewed plan/specification. Returns a durable experiment; AI generation advances to review, never automatic execution. |
| `GET .../runs`, `GET .../runs/{run}` | Owner-scoped history and detailed actual experiment state. |
| `PUT .../runs/{run}/plan` | Review-only scenario editing with a new canonical plan hash; original AI proposal remains separately recorded. |
| `POST .../runs/{run}/execute` | Explicit saved-plan approval/hash, optional approved read-only repetitions and an owner-scoped comparable baseline. |
| `POST .../runs/{run}/cancel` | Stops queued work and releases bounded admission; an already issued approved request cannot be undone. |
| `POST .../runs/{run}/interpret` | Actual approved local model receives bounded retained evidence; inference is separate from deterministic results and must cite existing H evidence IDs. |
| `GET .../runs/{run}/summary`, `GET .../runs/{run}/evidence/{Hn}` | Actual HTTP sample statistics and private integrity-checked evidence artifacts. |

`BackendTestingRun` persists target/version, owner, proposal, reviewed plan/hash, evidence, inference, comparison and bounded admission state. Migration `e512bc61f239` extends the existing schema. Artifacts use the existing project-scoped registry and SHA-256 integrity checks. This typed evidence is the future Insights integration boundary; it does not authorize future-phase implementation.

## Execution and security boundaries

- Private requests reuse the exact owner/version/run of a running gVisor preview. A fixed bounded helper issues HTTP inside that existing isolated application container; no host import, host application execution or extra workload container is introduced. Missing hardened runtime prerequisites fail closed.
- Source declarations and OpenAPI are data. Source is read through existing immutable snapshot verification. JSON/YAML depth, node count, size and operation budgets reject recursive or oversized documents; remote/cyclic references and unsupported schema execution features do not run.
- External transport retains public-address validation, numeric-IP pinning with hostname TLS verification, exact HTTPS origin/path/method grants, bounded connection/read deadlines, no environment proxy, no cookie reuse and redirect validation. It was not exercised against an external API because none was authorized.
- Credential profiles refer to existing project-managed secrets; selecting them requires project administration. Only a selected Bearer profile reaches the approved target, never BuildSphere session credentials. Selected values are redacted before persistence/artifact creation. The controlled fixture deliberately echoes its disposable token to verify redaction.
- Every admission/send checks tenant ownership and current exact preview; active workers recheck current user/project authorization. Two database-backed slots globally and one active experiment per project bound admission. Each execution has a 180-second worker deadline, at most 10 steps and 30 total requests. Read-only load is sequential, at most five repetitions and two requests per second, with separate scope and execution approval.
- Deterministic status, JSON pointer/value, schema, retained-header, body-content and latency assertions retain actual/expected evidence. Declared JSON response MIME and schema checks are additional to HTTP status. Multi-step bindings accept bounded scalar identifiers only; a failed step stops dependent actions.
- Cancellation releases experiment capacity without claiming rollback of application mutations. The independently owned source preview intentionally survives an HTTP experiment; stopping/restarting it disposes its temporary application state. No permanent HTTP clients, browser sessions or additional containers are created by this lab.

## Supported scope and genuine limitations

Requests use bounded JSON bodies and JSON/UTF-8 response inspection. Existing curated Flask/Express private runtimes can expose HTTP APIs; the Phase 12 acceptance fixture is actual Flask plus disposable SQLite. A frontend-only React/Vite runtime is not an API server. Next.js remains unsupported by the existing curated preview recipes. Earlier Phase 10.1 stack/isolation limitations continue to apply.

OpenAPI 3.0/3.1 JSON/YAML supports a restricted safe JSON Schema subset, including bounded objects, arrays, required properties, enums and scalar bounds. Remote/cyclic references, reference siblings, regex patterns, combinators and unsupported constraints are rejected or reported as unsupported. No fuzzing completeness or full OpenAPI conformance is claimed.

Bearer test credentials are supported; browser cookies, OAuth orchestration, mTLS, arbitrary custom headers, multipart uploads and direct database/SQL instrumentation are not. Use disposable, narrowly scoped test credentials and managed references, never production credentials or inline secrets in scenario bodies. Redaction removes selected known values and recognized secret patterns; it cannot prove removal of every transformation an arbitrary target might encode into its response. Persistence is demonstrated through subsequent API reads, not inferred database traces. The lab does not fabricate internal spans or claim that a 200 response proves correctness.

Load statistics are bounded sequential samples, not a distributed stress test or production-capacity benchmark. Diagnostic concurrency is bounded within an API process; distributed production admission remains a release-readiness requirement. AI proposals and recommendations require review: valid structure/citations do not prove semantic correctness. There is no automatic source repair.

The existing local-model context/output budgets limit an AI proposal to two generated requests. The owner can expand the reviewed scenario to ten requests in the structured editor. Complex goals and large route inventories require a narrower scope or reviewed expansion; an AI proposal is not a claim of complete API coverage.

## Acceptance evidence

Private-preview engineering acceptance record. Reproducible runtime data and five actual screenshots are linked below; publication and owner acceptance remain separate gates.

All seven hosted jobs passed on captured candidate `370e027` ([CI](https://github.com/YushBytes/BuildSphere/actions/runs/50516678709)). PostgreSQL: 1251 passed/32 skipped; SQLite: 1245 passed/35 skipped. Frontend: 140 unit/component/integration tests and 70 captured-response browser tests passed. The separate gVisor job passed 11 Phase 12 tests and all four actual preview/browser walkthroughs; cross-system/security integration passed 14 tests on each database. Explicit skips remain distinct from passes. Final editor/context regression fixes are additionally covered by the targeted checks below and must be rerun in final-commit CI.

| Capability | Observed result and evidence |
|---|---|
| Source/specification discovery | Actual imported Flask routes, immutable file/line/hash associations, authorized JSON OpenAPI request/response contracts. Exact status, status-range and default response selection have deterministic precedence tests. |
| Reviewed AI scenarios | Approved local `qwen3.5:4b`, digest `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`; actual proposal retained separately from the owner-edited plan/hash. |
| Real authentication/ownership/workflow | gVisor Flask/SQLite: create 201, read persisted value 200, other-owner 403, anonymous 401, invalid token 401, invalid name 422, missing item 404 and protected response 200. Non-status assertions and applicable declared schemas passed. |
| Redaction | The controlled application echoed its disposable selected credential; persisted run/evidence did not contain the raw value. Project members cannot select administrator-managed credentials. |
| Genuine regression | A separately approved disposable control mutation changed health. HTTP remained 200, but expected JSON status `ok` became `broken`; H1 failed and comparison identified one newly failed outcome. Dependent actions stopped. |
| Diagnostics | Actual local-model findings cite retained H1, explain the observed `ok`/`broken` mismatch, and suggest a check without inventing an internal trace. Bounded schema, supplied citations and complete sentences are validated. The newest ten records are selected and older context is reduced to fit, preserving the stopping failure. Synthetic H12 context-selection regressions are separate unit tests, not real AI execution evidence. |
| Controlled performance | At `370e027`, three direct private-runtime `/slow` requests: HTTP median 1003.903 ms, p95 1005.468 ms. The separate browser-driven sample measured 1004.250 ms median and 1004.278 ms p95, also three requests. HTTP duration excludes controller/Docker-exec overhead. These numbers describe the disposable fixture and host only. |
| Cancellation/cleanup | Real private run cancelled after one response; queued repetitions stopped and the admission slot was released. Source preview remained available until explicitly stopped, after which its container was absent. A concurrency regression prevents worker finalization from overwriting cancellation. |
| Controlled TLS transport | Actual loopback TLS server verifies SNI, pinned address selection, redirect refusal, selected POST body/Bearer forwarding, CRLF rejection and no credential/cookie reuse on a following request. DNS/socket routing is controlled by the test; this is not external-customer API verification. |
| Targeted local checks | 14 backend/security tests passed, one hardened-runtime case explicitly skipped locally; strict lint/format/type checks passed. The skipped test requires actual runsc and the pinned modern image and is exercised separately in hosted Linux. Production build passed on the captured candidate. |
| Reviewed editor integrity | Two component regressions reproduced stale displayed JSON before the fix and passed afterward: removing an earlier request preserves the remaining displayed/submitted body, and removing an earlier assertion preserves another invalid JSON edit until corrected. Internal stable keys never enter the API plan. |
| Responsive regression replay | Two Playwright tests passed in 7.8 seconds, covering widths 1440, 1040, 820 and 390. Responses replay retained actual backend evidence; these tests establish frontend layout behavior, not new API execution. |
| Actual browser workflow | Passed against the actual backend: discovery/specification, real AI proposal, owner editing/hash approval, success, deliberate regression, real diagnostic response, three approved load requests, fresh load approval and keyboard cancellation. Tablet 820×1050 and mobile 390×844 had no horizontal document overflow. Scoped axe reported zero violations; a real active connector had no animation under reduced motion. |
| Publication | Exact final remote SHA and all seven job conclusions are resolved only by the post-commit publication receipt, never inferred from an earlier candidate. |
| External/owner/release acceptance | Pending. No external API is authorized; no product-owner approval is granted. All inherited gates remain mandatory. |

The live source-import seed uses the existing deterministic ingestion provider to create controlled project data; testing proposals and diagnostic inferences themselves call the actual digest-verified local Ollama model. Browser fixture replay, controlled transport tests and actual isolated runtime execution remain separate evidence categories.

An inherited PID-exhaustion result-collection probe failed once in candidate CI before Phase 12 execution, then passed unchanged on retry. Its completion/PID/timing assertions are retained and failure diagnostics now include exit/resource metadata. Reproduction and sustained release-host stress verification remain an explicit [release gate](../../PRE_PRODUCTION_RELEASE_CHECKLIST.md); a successful retry is not proof that the underlying intermittent issue is resolved.

The revised workspace uses available container width, rather than only window width, to adapt around the existing navigation. Desktop setup and evidence panes scroll independently with persistent run controls; narrow layouts put the active experiment before setup. No horizontal clipping is used to hide controls or evidence.

## Runtime walkthrough and visual evidence

The five screenshots are actual production-build browser captures from `370e02705a4b8a00434013eb954d5d9d75f555c1`, [runtime job](https://github.com/YushBytes/BuildSphere/actions/runs/50516678709/job/155872636833), [original artifact](https://github.com/YushBytes/BuildSphere/actions/runs/50516678709/artifacts/17321572756). They were inspected after capture. The explicit development-identity warning is intentional and does not attest production authentication. The later final-commit receipt must reverify the delivery commit; these image bytes are not relabelled as final-commit captures.

1. [Review actual AI proposal](evidence/running-backend-review.png): authorized private source version, scoped disposable credentials and a reviewable unexecuted scenario.
2. [Desktop deterministic evidence](evidence/running-backend-desktop.png): owner-edited scenario actually passes status, JSON value, declared JSON MIME and schema checks; source file/line association accompanies the measured request.
3. [Deliberate regression and diagnosis](evidence/running-backend-regression.png): a separate approved API scenario changes disposable health state. The same reviewed health assertion fails despite HTTP 200; the actual model cites H1.
4. [Mobile evidence workspace](evidence/running-backend-mobile.png): active results precede setup, controls wrap and evidence remains readable at a 390×844 viewport. Tablet layout was tested separately at 820×1050.
5. [Approved sequential load](evidence/running-backend-load.png): three actual `/slow` exchanges and measured sample statistics. A subsequent five-repeat run verifies a fresh approval, reduced-motion active connector, keyboard cancellation and cleanup.

[Direct runtime evidence](evidence/runtime.json), [browser workflow evidence](evidence/browser-evidence.json), and [capture/environment/SHA-256 manifest](evidence/capture-manifest.json) retain the measurements and provenance. Source-version and project IDs are controlled disposable test fixtures. Imported application execution uses Linux gVisor; this Windows workstation does not provide runsc, and local unsupported execution continues to fail closed.

## Measured rendering scope

The actual browser run used Linux `7.0.0-1021-aws`, Intel Xeon 6975P-C, four logical CPUs and 16,463,355,904 bytes host memory; HeadlessChrome 159.0.8154.6, 1440×1000, DPR 1. The completed three-request workspace contained 438 DOM nodes. A 120-interval idle `requestAnimationFrame` sample lasted 1984.7 ms: median 16.7 ms, p95 16.7 ms, maximum 16.8 ms. The direct runtime diagnostic took 17,847 ms on this host.

This is an idle headless rendering smoke sample, not physical-GPU throughput, interactive-load certification, a sustained memory benchmark or proof of 60 FPS on customer devices. No WebGL scene is needed for these measured HTTP pathways. Physical-device/GPU performance, human accessibility and sustained release-host resource-exhaustion recovery remain unverified release work.

## Frontend acceptance

The [permanent frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md) applies.

- [x] Actual discovery, reviewed scenarios, success/failure and request inspection.
- [x] Actual private-preview authentication, ownership, persistence and contract evidence.
- [x] Regression, bounded load, cancellation and cleanup.
- [x] Real local AI proposal and evidence-cited diagnostics.
- [x] Automated desktop/mobile interactions, keyboard focus/cancellation, reduced motion, scoped axe and overflow checks.
- [x] Five essential runtime screenshots inspected and provenance retained.
- [ ] Product-owner visual and functional approval.

**Separate publication acceptance:** verify final remote HEAD and all seven hosted jobs on that exact SHA after this report is committed. The final delivery receipt supplies the SHA, CI URL and conclusions; this self-referencing document does not guess a future CI result. No passing engineering check grants owner approval or starts Phase 13.
