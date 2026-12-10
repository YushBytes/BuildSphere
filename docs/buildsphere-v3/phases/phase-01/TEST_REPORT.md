# Test report

Historical Phase 0 counts remain 1055 passed, 3 failed and 9 skipped on Windows. Scripted Bench remains 29/31. Both are historical results.

Phase 1 project-intelligence regression testing uses `python -B -m pytest -q tests/project_intel --ignore=tests/test_parser.py -o cache_dir=outputs/phase01/pytest-cache` against disposable SQLite. The deterministic integration test covers full archive ingestion, scoped semantic and source routes, repeat job submission, fabricated citation rejection, shared membership checks and cancellation. The separate browser runtime uses a real API and worker and controlled source archive with subprocesses bound to loopback. It intercepts external browser network requests only.

## Final local outcomes

| Command | Result | Scope |
| --- | --- | --- |
| `python -B -m pytest -q tests/project_intel --ignore=tests/test_parser.py -o cache_dir=outputs/phase01/pytest-cache` | 129 passed, 0 failed, 0 skipped, exit 0 | Disposable SQLite. Never collects the protected parser test. |
| `npm.cmd run lint` and `npm.cmd run build` from web | Exit 0 | Production Next build with TypeScript check. |
| `npm.cmd test` from web | 94 passed, 0 failed, 0 skipped, exit 0 | Vitest frontend regression. |
| `python -B -m mypy --cache-dir outputs/phase01/mypy` | 188 source files, exit 0 | Repository type suites. |
| Ruff strict lint and format verification | Exit 0 | Changed Python files. |
| `python -B outputs/phase01/runtime.py` | Browser exit 0 | Real app, fresh schema, API, worker, two snapshot versions and pinned local inference. |
| `python -B -m scripts.evaluate_local_source` | Exit 0 | 30 cases dispatched, quality gate FAIL. |

The real browser completed an explanation, activated a citation using Enter, verified focus landed on the source, and confirmed an alternate version cleared the old result. Desktop and 390 px narrow runs had zero scoped axe violations and no detected page errors. The 390 px viewport had no horizontal overflow. The local harness used a controlled source archive and labelled development identity. It stopped all three owned services. See [browser evidence](browser-verification.json).

The two historical Bench failures concern SRS traceability. The existing scripted benchmark measures engineering brief fidelity and reproducibility. Source explanation uses the new source corpus with immutable citations. The two distinct benchmark scopes retain their own measures.

The first hosted Phase 1 run ([48515386523](https://github.com/YushBytes/BuildSphere/actions/runs/48515386523), `886bbb9612549a21528d59afe3d605989e3828d4`) exposed a packaging issue. API and worker processes could not import HTTPX in the production image because the dependency was declared only in the development extra. The correction moves the existing `httpx==0.28.1` pin to runtime dependencies. The next run must independently verify the new commit.

[Run 48516541130](https://github.com/YushBytes/BuildSphere/actions/runs/48516541130) on `25a0a5f4edf70c6835293c812fb158041ebdc7a1` verified API and worker startup, then exposed a preexisting order dependency in the Compose recovery smoke. The case outcome and report are written by distinct workflow tasks. The test observed a terminal case and an immediate report 404 while the report task was pending. The smoke now waits up to 30 seconds for publication, retries only the transitional 404, and retains the exact 200 and report-content assertion. The workflow and product recovery behavior are unchanged.

## Quality correction checks

- `python -B -m pytest -q tests/project_intel --ignore=tests/test_parser.py -o cache_dir=outputs/phase01-correction/pytest` completed with 143 passed and no failures. Focused final grounding and workflow rerun had 35 passed. Existing parser exclusions and assertions were retained.
- Ruff strict lint and formatting, mypy (189 source files), production Next build, 94 Vitest tests and bundle secret scan passed.
- `python -B -m scripts.evaluate_local_source` completed all 30 unchanged cases. The guarded result was 18/18 supported and 12/12 unsupported.
- The isolated production-build Playwright run used actual SQLite, API, worker and Ollama for successful interpretation, server source answers, runtime refusal, cancellation, citations and version switching. Controlled browser responses exercised invalid-citation and model-unavailable states. The actual server rejection path was tested independently with a recording transport. Desktop and mobile had zero axe violations and the 390 px viewport had no horizontal overflow.
- The initial browser run matched both the Next route announcer and product alert. Narrowing the locator to the exact error fixed the harness. The final full scenario run exited 0. [Browser receipt](correction-browser-verification.json).
- Final hosted CI must match the exact published documentation commit. It is recorded in the publication receipt rather than inherited from the Phase 1 baseline.
