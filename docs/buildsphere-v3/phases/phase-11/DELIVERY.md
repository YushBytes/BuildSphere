# Phase 11 AI User Testing Lab

Implementation candidate on `feature/buildsphere-v3`, extending `3c02a06faf4685b3e4f89438c1e725500a28cfb3`. Phase 10.1 is eligible for conditional development acceptance. Product-owner approval and all inherited production gates remain outstanding. Phase 12 requires separate authorization.

## Product and evidence

The project testing workspace observes an authorized target, asks the existing approved local Ollama model for a simulated persona and application-specific task, and presents a structured editable plan. Execution requires explicit approval of the exact saved plan hash. Each deterministic assertion is measured by Playwright. Successful, failed, cancelled and cleanup-pending states come from persisted execution state. AI recommendations are separately labeled interpretations and must cite retained evidence IDs.

Planning observations retain their `P` IDs. Fresh execution observations use `E` IDs. Screenshots use the existing project-scoped content-addressed artifact registry, with integrity checks on retrieval. Records retain the reviewed action, assertion outcome, elapsed browser work, bounded ARIA observations, actual console/network events and automated axe findings where collected. Step replay displays captured states. Continuous video, human emotions, heatmaps, physical-device evidence and full accessibility certification are unavailable. Automated durations include relay and capture overhead.

Optional source linkage is pinned to an authorized immutable version. Code Explorer links retain that version. X-Ray links require a ready analysis of the exact snapshot. Typed testing artifacts and session/evidence references establish the future Insights integration boundary.

## Isolation and authority

Every test browser runs in its own disposable gVisor container, separate from the imported application. It has fresh browser storage, a read-only root, non-root identity, no host mounts or published ports, no capabilities, no-new-privileges, network disabled, bounded memory/processes/tmpfs and a process deadline. Existing private previews remain separately owned and version-bound. The testing control plane relays requests only to the exact authorized preview or website grant. It forwards no BuildSphere credentials.

Fresh browser storage does not reset a private preview's server-side data between personas. That disposable application state lasts until preview stop/restart. Live website authentication, cross-origin asset grants, downloads, arbitrary browser scripts and production mutations are unsupported. Optional website/source association is owner-selected context, not attestation that the remote website runs that source version.

Private preview mutations require explicit disposable-data approval. Live websites support public HTTPS GET navigation and observations within an exact-path grant, including explicitly approved asset paths. Cookies and authorization credentials are omitted. Every website request resolves and validates all addresses, pins the selected public address for TLS, verifies the original hostname and validates redirects against the same grant. Private, multicast, reserved and translated address ranges are refused. DNS, network bodies, request counts and elapsed work have bounded budgets. Scope/transport failures remain distinct from recorded application HTTP failures.

Database reservations allow two active testing slots and one active session per project. Runs have a three-minute control deadline. Cancellation interrupts browser work and checked model requests. Confirmed removal releases the slot. Interrupted workers are reconciled on session inspection and admission, with the container process deadline as a final resource bound. Cleanup failure retains its reservation and is reported explicitly.

Local AI interpretation admission is bounded to one request per API process, and authorization is rechecked during inference. Database browser reservations coordinate processes; interpretation admission needs deployment-wide capacity review before shared production operation. The automated accessibility scan uses axe's same-page legacy mode so the policy can continue blocking application-created tabs. Cross-origin frame coverage is restricted. Evidence reports omitted events and truncated ARIA excerpts explicitly.

## Integration contract

The authenticated project API is `/v1/projects/{project_id}/user-testing`. `POST /plans` persists the exact authorized target and asynchronously observes it before proposing a plan. `GET /sessions/{id}` returns current state, original AI proposal/provider/model/digest, reviewed plan/hash, source version and measured evidence. `PUT /sessions/{id}/plan` preserves the original proposal. `POST /sessions/{id}/execute` requires `approve_plan: true` and the exact current `plan_hash`. `POST /sessions/{id}/cancel` stops authorized work; `/interpret` produces separately labeled cited recommendations. `/screens/{P0|E0…E8}` retrieves integrity-checked PNG evidence. These are actual APIs, not future-phase placeholders.

Website transport and browser action contracts reside in `src/sandbox`; the existing guard prohibiting project-analysis network execution remains unchanged. The internal `private-testing-browser/v1` contract exchanges fixed actions, bounded pending requests and real browser observations. Only the trusted relay validates and fulfills requests. Application text cannot choose tools, grant authority or bypass reviewed action boundaries. The Phase 10.1 runtime and browser contracts remain intact. Screenshot artifacts carry project, session, evidence and immutable-version references for future Insights consumers.

## Verification

The passing real-runtime/browser candidate is `142e19e2dd1e549fc6600bb0139b319a2ae34cdb`, [workflow 50416069355](https://github.com/YushBytes/BuildSphere/actions/runs/50416069355). Its hardened job passed actual AI generation, successful keyboard navigation, failed assertions, cancellation, PNG retrieval, tenant/version denial, cloud-metadata request blocking, browser cleanup and grounded recommendations. The production-web walkthrough passed editable plan approval, two real form assertions, captured-state replay, recommendations, failed mobile testing, cancellation, scoped axe checks and no horizontal overflow. Existing Phase 10/10.1 browser walkthroughs also passed. The successful form plan was owner-reviewed by test automation; the original AI proposal remains retained rather than being represented as independently correct.

Focused local verification passed 15 Lab tests plus the unchanged project-analysis network boundary guard; its one actual-runtime case is deliberately skipped without gVisor and separately passed on the hardened runner. SQLite migration upgrade, drift check, downgrade and re-upgrade passed. Strict Python lint/types and frontend lint/types passed. A controlled real TLS server verified SNI/hostname validation, pinned socket destination, redirect scope and omitted credentials; this fixture is not an external website test.

[Measured evidence](evidence/measurements.json): the controlled successful/failed/cancelled sequence took 113.49 seconds after source-preview startup. Initial mobile observation took 1,218 ms, intentional failed assertion 3,378 ms, and local-model runtime interpretation 31,792 ms. The workspace proposal took 39,916 ms; its form execution observations took 1,225 + 425 + 809 = 2,459 ms. Browser timings include capture/scan overhead and are single hosted samples, not human task times, throughput claims or service guarantees.

[Plan review](evidence/review.png) · [Successful desktop form journey](evidence/desktop.png) · [Failed mobile journey](evidence/failure.png). These three actual runtime screenshots were inspected. The workflow artifact also retains responsive workspace captures, trace/error evidence where applicable, API logs and real-model runtime JSON. Final publication is verified against the final remote commit and all seven hosted jobs after the report commit; its receipt is delivered separately rather than self-certifying future CI results.

An authorized external website URL and exact read-only paths were requested from the product owner. Verification of a customer-owned public target remains pending that information. Local Docker lacks gVisor, so imported execution uses the existing hardened hosted runner. Controlled transport fixtures and mocks must remain identified as test evidence.

## Frontend acceptance

The [permanent frontend quality standard](../../FRONTEND_QUALITY_STANDARD.md) applies. The workspace centers the actual browser frame and its measured journey, with a source/target setup rail, explicit action review and contextual evidence inspector. Original project tokens and purposeful CSS connectors replace decorative graphics. On mobile, an active session precedes setup controls.

- [x] Actual successful and failed browser journeys.
- [x] Real simulated-persona/task generation and grounded recommendations.
- [x] Actual console, network and axe evidence with unavailable states preserved.
- [x] Mobile emulation, cancellation, authorization and cleanup verified.
- [x] Responsive workspace and immutable source-version references verified against the backend.
- [x] Three to five essential runtime screenshots inspected.
- [ ] Product-owner visual and functional approval.

Publication gate: verify all seven jobs against the exact final remote SHA; consult its GitHub checks and the final delivery receipt.

Installed frontend-design, frontend-ui-engineering, security-and-hardening and accessibility-engineering guidance informed implementation. Existing Playwright and axe provide automation. Other available skills included browser-testing-with-devtools, performance-optimization and imagegen. The baseline design research remains applicable. Additional references include [Linear workflow hierarchy](https://linear.app/changelog/2026-03-12-ui-refresh), [Playwright context isolation](https://playwright.dev/docs/next/browser-contexts), [ARIA observations](https://playwright.dev/docs/aria-snapshots) and [axe coverage limits](https://github.com/dequelabs/axe-core). The existing axe version was added to the integrity-locked browser image and its Node audit returned zero known vulnerabilities. Package metadata identifies Playwright as Apache-2.0 and axe as MPL-2.0; production redistribution review remains a release obligation.

21st's read-only UI checks reviewed the workspace component and styles and returned no findings. Runtime browser inspection and owner approval remain separate requirements.

AI proposals can suggest incorrect expected outcomes or unrelated steps. Review/edit them before approval; deterministic execution reports mismatches as failures. Citation validation establishes retained references, not independent semantic correctness. Recommendations remain AI interpretations requiring judgment. The final refinements improve concrete accessibility-rule context, current-session status consistency and explicit runtime-limit verification. Final verification also exposed a preserved preview-diagnostics proxy timeout: a valid 31-second model response exceeded the general 30-second proxy budget. The specific diagnostics route now has a 110-second budget around the existing bounded model operation; general API deadlines and all assertions remain unchanged.

Inherited Auth0/provider verification, private repository authorization, erasure/retention, human audio/accessibility, native redistribution and production security requirements remain mandatory and unverified.
