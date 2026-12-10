# Actual screenshot and browser evidence index

Audit code `efc68739f46addb65833e4997012ea4c6cd9aabc`, V3 branch; production Next app, real local API/worker and disposable SQLite, development identity explicitly labelled. Desktop viewport 1440×900; mobile home viewport 390×844. No response fixtures are used in these captures; only external network requests are aborted. Source screens show only the curated six-file repository sample, with no environment files or private credentials.

- [code-desktop.png](screenshots/code-desktop.png) — actual local route capture.
- [home-desktop.png](screenshots/home-desktop.png) — actual local route capture.
- [home-mobile.png](screenshots/home-mobile.png) — actual local route capture.
- [projects-desktop.png](screenshots/projects-desktop.png) — actual local route capture.
- [repository-desktop.png](screenshots/repository-desktop.png) — actual local route capture.
- [xray-3d-desktop.png](screenshots/xray-3d-desktop.png) — actual local route capture.
- [xray-city-desktop.png](screenshots/xray-city-desktop.png) — actual local route capture.
- [xray-desktop.png](screenshots/xray-desktop.png) — actual local route capture.

[Browser observations](evidence/browser-observations.json) record exact route URLs, HTTP outcomes, API response status list, visible text, errors and graphics probes when capture succeeds. Session configuration is development identity, not real OIDC. Archive analysis is real deterministic backend work, not AI-generated application understanding. Capture timestamps are bounded by runtime start/end in [runtime summary](evidence/runtime-summary.json). Unsupported/unavailable behavior remains explicit.


## Authorized contrast repair follow-up

See [owner authorization, root cause, repeated browser checks and four reviewed screenshots](ACCESSIBILITY_REPAIR.md). This later scoped exception supersedes earlier no-frontend-change/unresolved-R-31 checkpoints; historical baseline results and requirement IDs remain unchanged. Final committed CI and owner visual approval are separate gates.
