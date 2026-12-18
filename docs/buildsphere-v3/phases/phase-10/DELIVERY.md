# Phase 10.1 Private Deployment Preview corrections

Implementation candidate extending baseline `821275a8d9a099f70080fad589d32113a7c1e70c`. Owner acceptance is pending. All inherited release gates apply. The Phase 10 baseline record follows this correction record.

The existing workspace now offers an isolated interactive browser for curated React/Vite, Express and Flask recipes, alongside the passive fallback. Application scripts execute in disposable Chromium inside the run's gVisor boundary. The trusted workspace receives bounded PNG frames and sends explicit pointer, keyboard, navigation, text and reload commands through authenticated run/version-scoped APIs. No imported HTML, cookies, browser protocol endpoint or scripts enter the trusted origin. Native input uses the image's logical viewport coordinates. Dedicated Tab and Enter controls provide keyboard operation, and the passive viewer supplies a readable alternative. The remote accessibility tree is unavailable. The workspace includes keyboard controls, a bounded application-text view and passive fallback.

## Supported execution and provisioning

- React 19.3.1 and React DOM 19.3.1 with Vite 7.3.8, React plugin 5.2.0 and TypeScript 7.1.2 build offline and run the built application on sandbox loopback.
- Express 5.3.0 supports a root `index.js`, `server.js` or `app.js` entry and application-owned disposable memory or files.
- Flask 3.1.2 supports `app.py` exporting `app`, with optional SQLite on disposable tmpfs.
- Existing dependency-free HTML and standard-library WSGI recipes retain their previous runtime and passive viewer.
- Accepted Node declarations use the exact curated version or its caret/tilde spelling. Additional packages, arbitrary install scripts, URL dependencies and unresolved environment names fail closed. Imported package-manager commands never run. A trusted image build installs the reviewed, integrity-locked package graph before any imported source is present. Execution uses the resulting locally provisioned digest with `--pull never`, no network and no host mounts.
- Next.js is detected and refused. Its rendering server, native modules, dependency profile and larger build process require a separately verified profile. React/Vite support does not establish Next.js compatibility.

The modern profile shares a maximum 1 GiB memory/swap, one CPU, 256 processes and bounded 256 MiB source and temporary filesystems between the application and browser. The existing 15-minute lifetime, tenant admission, immutable source verification, read-only root, non-root execution, capability removal, no-new-privileges and confirmed cleanup apply. Chromium uses the outer gVisor boundary for hostile content isolation. Application and browser share a disposable trust boundary and carry no platform credentials. They must never be presented as mutually isolated services. HTTP and WebSocket browser routing permits only the exact application loopback origin. Kernel-level `--network none` also restricts non-HTTP connections. Browser downloads, service workers, popups and permission grants are disabled or blocked. Browser startup and first rendering must succeed before reporting Running.

## Integration contracts

`POST /v1/projects/{project}/preview/runs/{run}/browser` uses `private-preview-browser/v1`. Requests contain the immutable `version_id`, viewport width and one bounded action. Actions are view, navigate, click, type, key and reload. The response binds PNG pixels to the exact run and version. Authorization and lifecycle are checked before and after execution. State-changing actions require the initiating account. Browser state belongs to the run and disappears when the container is removed. The read-only `private-preview-http/v1` observation contract remains available. `POST /v1/projects/{project}/preview/runs/{run}/probe` establishes `private-preview-runtime/v1` for owner-authorized disposable HTTP tests. It accepts bounded GET/POST/PUT/PATCH/DELETE requests, an origin-relative path, a 4096-character body and JSON or form media type. It forwards no platform headers or cookies, follows no redirects and always targets port 8080 within the exact sandbox. Results are bounded text inside a JSON envelope. These contracts establish integration boundaries for later phases, which require their own implementation authorization.

## Verification record

The implementation candidate at `a22910dde78a535137afc84c6bc2381a0a4cfced` passed all six framework/profile tests on real gVisor, including JavaScript text changes, disposable form submissions, authenticated HTTP mutations, source/version rejection, same-project peer rejection, inspected memory/PID/network/mount restrictions, restart reset and confirmed cleanup. Real approved Ollama inference against the running Flask application passed its schema and runtime/source citation checks. Two production-build browser walkthroughs passed against the actual API and gVisor, covering the original passive viewer and modern interactive workspace. The desktop, tablet and mobile screenshots were inspected. The final publication run repeats these checks with viewport-state preservation, explicit browser egress rejection, accessibility assertions and saved diagnostic evidence.

[Runtime and browser evidence](https://github.com/YushBytes/BuildSphere/actions/runs/50358192193/artifacts/17254562053) contains five essential screenshots and per-stack measurements. The samples recorded 8,825 ms for Express, 11,808 ms for Flask and 8,220 ms for React/Vite from Start through the first interaction, including authorization/security assertions in the test. Individual navigation calls took 318�416 ms and clicks 249�259 ms. These are individual hosted-runner observations. They establish no percentile or rendering-frame-rate target. Local trusted blank-browser probes passed. Local Docker has no registered gVisor runtime, so imported applications were executed only on the hardened hosted runner.

Focused local verification passed five tests with six expected runtime skips. Strict Ruff, format and mypy checks passed. The production frontend, Compose browser integration, PostgreSQL/SQLite tenant integration, dependency audit and benchmark jobs passed on the implementation candidate. The final answer must provide the exact published remote commit and all seven final CI conclusions. The canonical status is the GitHub Actions run attached to that exact commit.

The curated Node dependency audit returned zero vulnerabilities after patching Vite, Express and esbuild. Linux Python dependencies and Chromium are installed in the trusted image build. Image licensing, native redistribution and all production readiness requirements remain release gates.

## Frontend acceptance

- [x] Hosted real application browser interactions and disposable form submission.
- [x] Desktop, tablet and mobile runtime screenshots inspected.
- [ ] Responsive sizing, keyboard controls, focus exit and error states verified.
- [x] Application lifecycle, passive fallback and actual backend integration verified.
- [x] Runtime diagnostics verified against the real approved local model.
- Exact final publication requires all seven hosted checks. Consult the final commit�s GitHub Actions receipt.
- [ ] Product-owner visual and functional acceptance.

The installed frontend-design, frontend-ui-engineering, security-and-hardening and accessibility-engineering instructions were read and applied to composition, focus behavior and trust boundaries. Existing installed Playwright and browser automation provide verification. No unavailable skill is claimed. The baseline reference research remains applicable to this application-centered workspace. Additional implementation references include [Playwright container guidance](https://playwright.dev/docs/docker), [Vite builds](https://vite.dev/guide/build.html) and [Flask deployment](https://flask.palletsprojects.com/en/stable/deploying/). No graphics library or paid service was added.

---

# Phase 10 Private Deployment Preview

Phase 9 is conditionally accepted for development progression at `b79f6cb3911f933b08be014c4629efe7f092dffc`. Human audio and accessibility review, native speech redistribution and existing production gates remain open. Phase 10 is an engineering candidate. Owner approval is outstanding. Phase 11 work is outside this delivery.

The project’s **Deployment Preview** page connects an immutable source selector, runtime controls, device widths, logs and local AI diagnostics to the authenticated Preview API. Its canvas uses actual HTTP responses from eligible preview runs. The browser renders a passive HTML projection in an opaque frame. It preserves allowed document elements and inline CSS, and blocks scripts, external assets, forms, nested documents and app-controlled navigation. Users navigate within the private application by entering a path in the workspace toolbar. This is a deliberately restricted viewer. Fully interactive browser sessions are an outstanding boundary for future work.

## Supported recipes

| Source | Build and runtime | Database |
|---|---|---|
| Dependency-free `index.html` | Stage verified text sources and run the pinned Python image’s static server on private loopback | None |
| Standard-library `app.py` with a top-level WSGI `app` function | Compile verified Python files inside the sandbox, then start the fixed WSGI host | Optional SQLite file on bounded sandbox tmpfs, recreated on each run |
| Package-managed Node and Python projects | Detect declared ecosystem, recognizable dependency names and literal environment names. Execution requires an approved offline recipe | Unavailable |

Detection inspects stored verified text, supported manifests and literal environment accesses. Dynamic requirements are unresolved until execution. The API accepts no secret values, custom commands, images, ports, remote URLs, Dockerfiles or mounts. Supported sandbox-provided environment names use disposable values. Unknown names block the Python recipe. Source acquisition and hashing reuse existing project intelligence storage. The input budget is 400 files and 4 MiB total inventory, plus the existing per-file source limits. The runtime never runs a package installation.

## Runtime and security boundaries

- The platform authorizes the account and project on every API call. Preview rows tie the initiating account to a project, immutable version and unique run ID. Observation and stop require the exact active run and version. The schema supports PostgreSQL and SQLite. A unique slot admits up to four runs per configured platform database and one per project. Starts reserve a slot before the background launcher acts. Replacement requires confirmed cleanup. Startup, running, stopping, failure and cleanup states come from the runtime and worker rather than a simulated progress timer.
- The existing Docker backend supplies the curated digest, runtime detection and process hardening. The preview adapter requires `runsc`, a read-only root, non-root identity, all capabilities dropped, no new privileges, private IPC and no networking except its sandbox loopback. There are no published ports, writable host mounts, host socket or inherited deployment credentials inside the workload. Limits are 256 MiB RAM/swap ceiling, up to one CPU, 64 processes and bounded 64/32 MiB tmpfs volumes. Startup checks apply a bounded deadline. The container has a 15-minute process deadline and automatic removal. Control-plane cleanup verifies container absence before releasing the slot. Application logs are bounded and scrubbed while the container remains available. Failed or removed containers can lose raw output. The persisted status and reason remain available.
- The internal HTTP relay targets `127.0.0.1:8080` inside the exact sandbox. It accepts only bounded origin-relative paths, does not forward caller cookies, credentials or headers, and does not follow redirects. Responses are capped at 512 KiB and transformed into markup or escaped text. The viewer strips URL-bearing and executable attributes and uses `sandbox` without permissions and a restrictive CSP. HTML preview links, forms, active JavaScript, remote media, streaming, WebSockets, user secrets and custom domains are outside this profile. Preview requests are same-origin, authenticated and private. AI receives a bounded verified source excerpt and recorded runtime state. Its structured result must cite supplied evidence and is labeled as a hypothesis. It cannot start a run, execute a command, or modify source.
- `POST /v1/projects/{project}/preview/runs/{run}/observe` with `{version_id, path}` returns `private-preview-http/v1`, the exact run and version, status, media type, bytes and safe projected document. Future browser and backend testing can use this read-only contract and the owner-scoped lifecycle routes. There is no direct host URL, public share token, generic destination proxy or permission grant to either future phase. Automated state-changing or active browser testing requires its own authorization and isolation contract.

## Acceptance and verification

| Requirement | Result and evidence |
|---|---|
| Immutable import, recipe and environment names | Verified against disposable static and Python ZIP snapshots through the actual API and browser. Package-managed recipes are explicitly reported as unsupported. |
| Hardened application execution, database, stop/restart and deadline | The hosted hardened-runtime job contains actual imported static and WSGI/SQLite execution tests, same-project peer denial, version mismatch, resource/port/mount inspection, restart data reset, failed startup and forced deadline cleanup. Consult the final CI receipt for the observed verdict. Local Docker Desktop lacked `runsc`; both actual launch requests returned 503. |
| Desktop, tablet and mobile workspace | Actual Edge session at 1440×1000, 820×1050 and 390×844. Keyboard viewport selection, server-provided runtime state and disabled Start verified. Zero page errors, horizontal overflow or scoped axe findings after correcting a duplicate main landmark. Local evidence shows the refused state. The hosted hardened job also exercises archive import, browser authentication, an actual running document, passive interaction, device sizing, logs and Stop through the production web build. Consult the exact final CI receipt and its `phase-10-real-preview` artifact for the observed result. |
| Runtime diagnostics and logs | Live logs and recorded-state diagnostics are implemented. The real-runtime test covers logs while running. A full-stack local Ollama diagnosis on a running gVisor host remains unverified. |
| Performance | The three local navigation-to-availability observations were about 3.17, 2.20 and 1.89 seconds. They cover browser navigation, version selection and actual engine refusal. These samples do not measure application startup or rendering throughput. Hosted runtime checks record a controlled expiry with a shorter test timeout. |
| Release | Existing production and erasure gates remain open. Preview operation requires a separately reviewed hardened runtime host and deployment profile. Owner approval is pending. |

[Desktop](evidence/preview-desktop.png) · [Tablet](evidence/preview-tablet.png) · [Mobile](evidence/preview-mobile.png) · [Browser observations](evidence/browser.json)

## Frontend decisions

The existing graphite, teal and Manrope workspace frames the application as the main surface. Viewport controls and paths sit above that surface, with runtime details grouped in a single inspector. Layout and focus adapt across widths. The user supplied the approved focus on actual application content and restrained effects. Owner visual approval remains outstanding.

Reference review covered [Linear](https://linear.app/) for workbench hierarchy, [Lusion](https://lusion.co/) and [Awwwards](https://www.awwwards.com/) for focal composition, [Spline](https://spline.design/) for interaction feedback, and [CodeCharta](https://codecharta.com/) for showing actual software-derived state. [Chrome Device Mode](https://developer.chrome.com/docs/devtools/device-mode/) and the open-source [Storybook Viewport](https://storybook.js.org/docs/essentials/viewport) informed width presets. [React Bits](https://reactbits.dev/), [Aceternity UI](https://ui.aceternity.com/) and [Magic UI](https://magicui.design/) were reviewed for control feedback. Their animation patterns and components added no necessary behavior to this workspace. [Motion accessibility](https://motion.dev/docs/react-accessibility) and [GSAP matchMedia](https://gsap.com/docs/v3/GSAP/gsap.matchMedia()/) informed the decision to keep state changes immediate. [Three.js](https://threejs.org/) and [React Three Fiber on-demand rendering](https://r3f.docs.pmnd.rs/advanced/scaling-performance) were considered. A real document viewer needs no GPU scene. No library, templates, fonts or third-party visuals were added.

Installed frontend design and security guidance informed composition and threat boundaries. Existing Playwright, Edge and axe supplied automated browser evidence. The installed Next.js route guidance was read before integrating the existing same-origin API proxy. No new design library was required. The current isolation model follows documented [gVisor networking](https://gvisor.dev/docs/user_guide/networking/), [Docker local logging](https://docs.docker.com/engine/logging/drivers/local/) and [iframe sandboxing](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/iframe).
