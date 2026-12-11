# Phase 4 verification

All local runs use disposable databases/output directories and the installed Python 3.12 environment. Protected tests/test_parser.py was not run or changed. No dependency/security/contrast threshold or existing assertion was weakened. Browser selectors were scoped to the new library and existing lazy disclosures; decision submissions remain asserted separately from the new visit writes.

| Check | Observed result |
|---|---|
| Backend security, project intelligence, identity and platform regression selection | 335 passed, one failed initially because URL parsing imported urllib outside the permitted GitHub module. Parsing was moved into the existing transport-boundary module. |
| Corrected analysis + workspace + signed security selection | 62 passed; includes the unchanged no-network/no-execution import-boundary assertion. The other 274 passing tests were not needlessly repeated locally; full hosted suites remain required. |
| New portfolio tests and signed OIDC security tests | 14 passed within the selections above; genuine authorization, bounded search/query count, own recent context, stale observation rejection, foreign versions, duplicate routing, archive/restore and forged ownership fields. |
| Portfolio performance benchmark | Four scenarios passed: 0, 12, 120 and 1000 disposable projects; see PERFORMANCE_AND_ACCESSIBILITY.md. |
| Captured workspace API contracts | One opt-in capture passed; new fixtures are actual API response shapes. Browser fixture tests do not constitute live backend verification. |
| Frontend Vitest suite | 112 passed across 13 files in the final local suite. Earlier runs exposed an unnecessary matchMedia call while the mobile menu was closed and one timing failure under concurrent load; the guard was fixed and the final suite passed without extending that assertion's timeout. |
| Frontend lint / TypeScript / production build | Passed locally; final client secret scan: 89 assets, no server-only code, key values or credentials. |
| Repository Ruff and configured strict checks | Passed; FastAPI Depends follows the existing B008 exception in ruff-strict.toml. An extra ad-hoc lint run without that configuration reported the framework idiom and is not represented as the repository gate. |
| Configured mypy | No issues in 192 source files; focused new portfolio/workspace modules also checked. |
| SQLite migration | Fresh upgrade to head, schema drift check, downgrade to a123456789bc, re-upgrade and second drift check passed. No new upgrade operations detected. |
| Desktop/mobile browser regression | Final result is recorded in evidence/verification.json after completion. Two existing mobile skips cover desktop-specific layout/keyboard scenarios, which run on desktop. |
| Genuine local runtime browser | Separate real API/worker/local-Qwen journey; final sanitized evidence/browser.json and walkthrough distinguish it from fixture-backed regression tests. |
| Hosted CI | Exact published SHA and all seven job conclusions are mandatory and reported in the delivery receipt/final handoff; an earlier commit's CI is not substituted. |

Initial browser iterations found ambiguous heading/project-link selectors after the library redesign and visit writes appearing in a decision-only submission assertion. Selectors now target the intended semantic element and the submission assertion filters the exact decision route. A queued-run count is intentionally not fixed: resuming a failed run can add another queued run and polling can retain a recent authorized snapshot for up to 20 seconds. The real queued project must be present instead.

The live runtime harness uses an explicitly enabled unverified local identity, real API/SQLite/worker, genuine immutable source import and the existing local Qwen adapter. A separate test-only adapter fault simulates model absence without stopping the owner's Ollama daemon. Test-only service faults and a handler barrier exercise retry/loading/running states. These ignored harness files and credentials are not shipped in production. Positive-path project responses are not intercepted or fabricated.

External Auth0/social/passwordless/recovery/abuse criteria remain unverified and deferred by the owner. No local fixture, signed issuer or development identity marks them passed.

## First published CI correction

Run48762420423 at c916910 completed six jobs successfully, including112 frontend tests,58 fixture-browser tests (two existing mobile skips), five live compose browser journeys, hardened runtime, integration/security and quality/audit. The comprehensive PostgreSQL job reported1091 passed,22 skipped and four failures; SQLite was skipped after that failed step. Three failures were synthetic performance fixture labels longer than the existing20-character analyzer_version column. The fourth caught workspace route registration importing the workflow layer from platform/api/router.py, contrary to the unchanged architecture invariant.

The fixture label now fits the existing schema. Workspace route registration moved to api.py, the established composition root, and the workspace router explicitly retains the service API-key dependency. Signed security tests additionally require401 when the service key is omitted. Neither schema limits nor architecture/security assertions were relaxed. The corrected local workspace, performance, signed-security and composition selection passed19 tests. This changes registration placement and test data, not rendered UI or route URLs; existing screenshots remain applicable. The corrected published SHA must receive its own complete seven-job run before delivery passes.

## Commands and local harness

Executed from the repository root with the installed environment (frontend commands from web):

```text
.venv312/Scripts/python.exe -B -m pytest -q tests/security tests/project_intel tests/test_identity.py tests/platform --ignore=tests/platform/test_postgres_integration.py
.venv312/Scripts/python.exe -B -m pytest -q tests/project_intel/test_analysis.py tests/project_intel/test_workspace_portfolio.py tests/security/test_phase4_workspace.py
.venv312/Scripts/python.exe -B -m pytest -q tests/project_intel/test_workspace_performance.py
.venv312/Scripts/python.exe -B -m ruff check src tests scripts
.venv312/Scripts/python.exe -B -m ruff check --config ruff-strict.toml <new Phase 4 modules/tests>
.venv312/Scripts/python.exe -B -m ruff format --check <new Phase 4 modules/tests>
.venv312/Scripts/python.exe -B -m mypy
npm run test
npm run lint
npm run typecheck
npm run build
npm run scan:bundle
npx playwright test -c ../outputs/phase04/entry-check.config.ts --workers 2
```

The ignored entry-check config uses the existing desktop/mobile Playwright configuration with the locally installed Edge channel. BUILDSPHERE_SCREENSHOT_ROOT sends local regression captures into outputs/phase04 instead of overwriting historical evidence. The separate ignored runtime.py/browser.cjs review harness starts only its own API/worker/Next/TLS processes and stops them in finally. Fresh migration checks use a unique disposable database with dotenv disabled; no owner database or environment file was changed. Exact hosted CI runs use the unchanged repository workflow and its complete SQLite/PostgreSQL/runtime selections.
