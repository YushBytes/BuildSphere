# Test and verification report

Commands were run with the existing Python 3.12 and installed frontend environments; no application dependency was added. Protected `tests/test_parser.py` is ignored by repository configuration and was not run. `.taste-skill/` and `web/AGENTS.md` were preserved and unstaged.

| Check | Actual local result |
|---|---|
| Full backend `pytest -q --ignore=tests/integration` at intermediate implementation | 1171 passed, 28 skipped, one existing AnyIO deprecation warning; predates final targeted refinements |
| Project intelligence + Bench + integration | 282 passed; intermediate refinement verification |
| Final shared/explanation/structured/understanding/Bench correction set | 91 passed before function-continuation refinement |
| Continuation + shared/explanation + Bench | 68 passed |
| Final lesson-scope + understanding + shared workflow + Bench | 55 passed; final correction and real-source regression included |
| Understanding + Bench after continuation | 33 passed |
| Frontend unit/components `npm run test` | 129 passed in 16 files |
| Refreshed real-backend frontend-contract capture | 1 passed |
| Desktop/mobile browser regression `npm run e2e` | 62 passed, two device-specific skips; 64 cases |
| Actual native Edge journeys A–J | All ten passed; zero page errors; separate mobile touch and controlled outage/recovery passed |
| Six real viewport axe/overflow checks | Zero violations and no overflow at each size |
| Backend baseline/strict lint and format checks | Passed; final changed paths included |
| Mypy | Passed, 203 source files |
| Frontend lint/types | Passed |
| Production Next build | Passed (final ninth build); no server was built over an active review server |
| Final client bundle scan | Passed, 90 client assets; no server-only code/key values/credentials |
| Declared backend dependency audit | No known vulnerabilities; existing isolated audit environment used |
| Production frontend dependency audit | Zero vulnerabilities |
| SQLite migration to current head | Passed in isolated review startup; no Phase 6 migration added |
| Docker Compose configuration | Passed |
| Local Docker daemon | Unavailable: existing Docker Desktop Linux-engine pipe absent; no live-container success claimed |
| Exact published PostgreSQL/SQLite/container/security/CI jobs | Post-publication gate; final delivery receipt and linked Actions run must verify all seven on exact HEAD |

Counts are overlapping runs, not additive totals. The complete hosted suites must pass the final published commit; intermediate local full-suite results are explicitly identified rather than presented as exact-final verification.

## Corrected failures

Initial cache reuse changed ordinary source-question semantics; automatic completed reuse was limited to teaching, with explicit saved-only lookup for ordinary source. Initial frontend selectors were ambiguous; scoped selectors and explicit accessible labels fixed the cause. Builds caught a test-selector option and a nullable coverage value; both were corrected. The first E2E run had six genuine desktop/mobile failures in source-scroll accessibility, depth selection and an absent aria-controls target; the final suite passes unchanged thresholds. The new Bench test initially used the wrong existing request field (`suite` instead of `suite_key`); corrected to the real API. A new regression fixture attempted to mutate a frozen response object; it now uses a replacement object. Native journey scripts were corrected to select a relationship-bearing declaration, disambiguate a practice topic, avoid Next's hidden route announcer and permit an honestly unavailable overview before selecting actual source. Final A–J results contain no failures.

Model-quality failures and their corrections are recorded separately in [AI quality evaluation](AI_QUALITY_EVALUATION.md). Failed intermediary screenshots and raw logs remain ignored local diagnostics, not final published evidence.

## Exact-commit CI correction

The first publication at `5ba2950e41ce99f62ca4705c81bced9b19b6cf5a` passed six jobs. Its complete PostgreSQL suite reported 1188 passes, 24 skips and two failures in the new missing-analysis Copilot checks. The full test order leaves the workflow registry deliberately unconfigured after the engine API fixtures; the two new tests had not requested their own workflow wiring, so dependency resolution returned 503 before reaching the intended 422 assertion. Each test now requests the existing isolated `wired` fixture. The 422 assertions and security boundaries remain unchanged. This is a test setup/order correction, not a database workaround or a relaxed assertion. Reproduction includes the preceding engine API tests, followed by the understanding module. The final published SHA must still pass all seven jobs, including both complete database suites.

The order-sensitive reproduction command `pytest -q tests/boom/test_engine_api.py tests/project_intel/test_understanding.py` now passes **37 tests**, with the existing AnyIO deprecation warning. Strict lint and formatting also pass. The final CI rerun retains every database suite and assertion.
