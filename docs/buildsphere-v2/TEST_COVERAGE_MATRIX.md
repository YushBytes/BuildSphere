# Test coverage matrix

| Area | Test evidence | Limits |
| --- | --- | --- |
| Domain services/API | Full existing suites on SQLite/PostgreSQL in CI; 79 latest targeted local regressions | 1,042 full local tests passed; 25 environment/opt-in skips; final visual commit CI is separate |
| AI/provider/metering | Provider SDK doubles, reserve/settle/failure/cancel, typed search, ownership and replay | Two authorized real Gemini checks; new stream adapter not separately live-tested |
| Decision memory | Journal request replay, revision uniqueness, tenant/evidence isolation, redaction and bounded current notes | Append-only shared notes; no deletion UI |
| Repository | Import/analysis/cache/cancel/resume, hash/credential/source bounds, graph literal scope, relationship paging/version compatibility | Supported parsers, static inference and bounded source only |
| Frontend | 94 unit/component/integration checks passed; lint/types/build passed | Final product-tour browser check is tracked separately |
| Browser | 46 checks passed, two intentional skips including final tour integration; desktop/mobile plus laptop/tablet, light/dark, modes, axe scans | Fixtures are intercepted contracts, separately distinguished from actual API verification |
| Real local API/browser | 495 tracked source files; six visualization modes, source/relationship changes, note revisions, graph scope, no page errors or failed requests | Saved c8bb527 source dataset; final visual refinement and final SHA need refreshed acceptance |
| Existing security/runtime | Six CI jobs including cross-system security, Docker/live browser and hardened gVisor passed at c8bb527 | All seven jobs passed at c8bb527; final visual/review commit needs its own result |
| Scale | Synthetic 40/500/2500-file workloads and actual source acceptance | No GPU frame-time, production load or main-relative speed certification |
| Bench | Original evaluator reproduced both below-threshold SRS narratives and negative control | No rubric/data manipulation; not live model quality measurement |

All local full discovery explicitly uses --ignore=tests/test_parser.py. CI checks out tracked files only, so that unrelated untracked file is absent. Preserved skips include platform/runtime/PostgreSQL availability; exact counts must be taken from completed runs, not inferred.

The large-repository browser regression now removes table nodes from the general-page fixture and supplies them only through the architecture-kind query; it verifies that the 3D view still includes them. Code workspace checks also assert the file-scoped graph request. Actual API/browser evidence confirms all 79 table nodes and the selected source symbol. Eight focused desktop/mobile checks passed after the last filter wiring.
