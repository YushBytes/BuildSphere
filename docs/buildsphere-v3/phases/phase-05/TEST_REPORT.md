# Phase 5 verification report

Local verification date: 12 December 2026 (Asia/Kolkata). Disposable review/test databases and workspaces were used. The owner's database, environment files and unrelated installed packages were preserved. No imported project was installed, built or executed.

| Check | Observed result |
|---|---|
| Backend repository lint | PASS, `ruff check .` |
| CI strict profile | PASS, complete configured `NEW_CODE` list including new acquisition package |
| CI format check | PASS, 326 files |
| Backend types | PASS, 201 source files |
| SQLite backend suite | 1,144 passed, 27 skipped, one existing dependency deprecation warning; 980.39 seconds |
| Separate cross-system integration suite | 14 passed; 152.49 seconds |
| Focused final acquisition/parser/network boundaries | 56 passed; 21.79 seconds |
| Final entire repository-intelligence suite after additional metadata redaction, binding kinds and intermediate budgets | 219 passed; 86.94 seconds. This includes the extra credential-display regression added after the full-suite run; counts overlap. |
| Opt-in real API fixture capture | 1 passed; actual new contracts captured, no production seed |
| Frontend unit/component/integration suite | 120 passed across 15 files after mobile file-selection race correction |
| Frontend lint / build TypeScript / production build | PASS |
| Disposable SQLite migrations | PASS: upgrade, drift check, downgrade to base and upgrade |
| Compose configuration validation | PASS, `docker compose config --quiet`; this does not start containers |
| Desktop/mobile browser regression | 58 passed, two pre-existing mobile skips; 3.0 minutes |
| Native Edge live journeys | See sanitized browser evidence and acceptance; real API, worker, source store and local Qwen |
| Six-size automated accessibility checks | No violations in the exercised acquisition/results screens; touch-mobile check also had none |
| Client bundle scan | PASS; server-only code/credential scan reported clean |
| Python tracked-pin dependency audit | No known vulnerabilities found; isolated temporary audit environment |
| npm lockfile audit | Zero reported vulnerabilities |
| Local Docker daemon | UNAVAILABLE: Docker Desktop Linux engine pipe absent; not marked passed |
| PostgreSQL / live Compose / exact-final-commit CI | Publication gate; independently verify hosted jobs in the delivery receipt |

The 27 SQLite skips are explicit opt-in frontend fixture capture, unavailable disposable PostgreSQL/backup tooling, real sandbox/tool-image/Compose runtime probes and a host symlink capability restriction. Existing meaningful assertions and thresholds remain intact. `tests/test_parser.py`, `web/AGENTS.md` and `.taste-skill` were protected and not edited/staged; the protected parser test was not run.

## New meaningful coverage

Structured JS/TS ranges/Unicode/nesting, imports/exports, aliases and ambiguous targets, parameter shadowing, malformed source, route identity/prefix confidence, conservative graph provenance, environment names-only evidence, signature credential protection, safe OpenAPI/schema declarations, external-reference non-fetching, duplicate YAML keys, unsafe constructors/aliases/depth/size, DNS destinations/pinning/SNI, credential-bearing URLs, exact redirects, content encoding/download/deadline limits, no repository token on codeload, managed-secret isolation/revocation, worker revalidation after queueing, archived-project guards, idempotency/artifact reuse, compatible reanalysis and canonical archive/cancellation behavior.

Frontend tests cover immutable-result contracts, server-derived progress, real raw upload/idempotency headers, user/project/time-scoped handoff, valid ZIP bytes/CRC/paths and selecting an API file before capability metadata arrives. Live touch-mobile testing found that timing race; it was fixed and rerun, not waived.

## Corrected failures and limits

Initial parser integration corrected the runtime callback signature and byte-buffer closure capture using actual installed APIs. Existing tests were updated only where the parser contract intentionally changed from regex heuristic to structured syntax, while retaining route/import/evidence and non-execution checks. Type/import/format defects were corrected. A test-generated ZIP timestamp difference was corrected by comparing identical bytes for idempotency. A cancellation test now raises the actual engine cancellation type instead of a ZIP-corruption RuntimeError. Browser selector ambiguity with Next's hidden announcer, asynchronous version-switch synchronization and a disabled-before-input keyboard target were corrected in the review harness. No application assertions were weakened.

The first restricted full-suite attempt was stopped and rerun with local subprocess access and per-test progress; it is not counted as a pass. Public example.com metadata retrieval genuinely failed and remains recorded separately from the successful python.org observation. Current-template link rejection is a verified safety outcome, not a successful full-stack import. Final remote publication/CI must be checked against the actual published SHA, not the Phase 4 baseline.

The final refreshed-contract frontend run observed one existing Copilot rendering test exceed its unchanged 5-second timeout during concurrent benchmarks/video encoding (119 passed, one timed out). It was rerun with two workers and unchanged assertions/timeouts; the final result is recorded below. Review-service expiry caused connection failures in two recording attempts; these were discarded and the restarted real services were checked again.

Final refreshed-contract rerun: `npm run test -- --maxWorkers=2` passed all 120 tests across 15 files in 76.92 seconds, with unchanged assertions and timeouts. Final `ruff check .`, complete CI strict/format profiles and `mypy` passed. All 54 final media hashes and documentation links were verified.
