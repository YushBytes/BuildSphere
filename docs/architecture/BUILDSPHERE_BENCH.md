# BuildSphere Bench architecture

BuildSphere Bench measures how well BuildSphere performs software-engineering tasks, using versioned datasets,
evaluators that call the real components, immutable results and honest comparisons. The methodology is in ADR-024;
metric definitions are in [`../testing/BUILDSHERE_BENCH_EVALUATION.md`](../testing/BUILDSHERE_BENCH_EVALUATION.md).

## Components

| Piece | Location | Role |
|---|---|---|
| Datasets | `src/bench/datasets/<suite>-<version>.json` (generator: `scripts/bench_dataset_core.py`) | Tasks, inputs, expectations, rubrics, scoring weights |
| Evaluators (`bench-eval-1`) | `src/bench/evaluators.py` | One per task kind; each calls the real BuildSphere component |
| Records | `src/bench/models.py` (migration `f3a4b5c6d7e8`) | `bench_suites`, `bench_tasks`, `bench_runs`, `bench_results` |
| Service | `src/bench/service.py` | Seeding (immutability), run creation (pinning), execution (checkpointed), reports, comparisons |
| Workflow | `src/bench/workflow.py` | Boom `bench_run@1`: `evaluate` → `report`; owned by Bench |
| API | `src/bench/api.py` | Suites, tasks, runs, results, reports, compare, regressions, overview |
| UI | `web/src/app/(app)/projects/[projectId]/bench/` | Overview, suites, start, run detail, results, comparison |

## Data model

```
bench_suites (key, version) unique ── dataset_sha256, scoring (+ sha256), evaluator_version, task_count
   └── bench_tasks (suite, key) unique ── category, kind, method, control, content (+ content_sha256)
bench_runs ── organization, project, pinned: suite version, dataset_sha256, evaluator_version, scoring_sha256,
              task_set_sha256, buildsphere_commit, provider_mode + provider_config, execution_config (task keys,
              max_tokens, time limit), status, boom_run_id, totals, report artifact + sha256
   └── bench_results (run, task_key) unique, insert-only ── status, score, metrics, evidence, failed assertions,
              failure category, task_content_sha256, duration, tokens, provider attempts, cost (null unless known)
```

## Run lifecycle

1. An owner or admin creates a run (`POST /bench/runs`, `Idempotency-Key` supported). The task set is pinned by hash.
   Configured mode records the provider and model it will use.
2. Boom `evaluate` loops over the pinned tasks. For each one it:
   - skips the task if a result exists (checkpointing);
   - stops on cancellation;
   - re-hashes the task (a mismatch records `integrity_failed`);
   - enforces the time limit and token budget (`skipped` with a reason);
   - skips scripted-only controls in configured mode;
   - runs the evaluator (evaluator errors are recorded as `error`, never as scores);
   - inserts the result once.
3. Boom `report` builds the JSON report (provenance, summary, pillars, the overall formula and weights, categories,
   safety counters, efficiency, the reproducibility digest, results and limitations). It stores the JSON and a
   Markdown rendering as content-addressed artifacts and records their hash on the run.
4. Cancellation goes through `POST /bench/runs/{id}/cancel` (the starter or an admin), which cancels the Boom run.
   Finished results are kept; no report is produced.

## Security and integrity

- Suites are public built-ins; runs, results and reports are project-scoped. Cross-tenant ids return 404, and members
  cannot start runs.
- Reports are read back through the artifact store, which re-verifies the hash. A tampered report returns `409
  artifact_integrity_failed`.
- Evaluators never execute benchmark code; task source is parsed by static analyzers only. Credential-shaped strings
  are not stored in datasets (placeholders are expanded at evaluation time).

## Tests

`tests/bench/test_bench.py` (13) and `tests/bench/test_evaluators.py` (6) cover:

- execution through Boom and honest reporting;
- reproducibility, regression and safety-regression detection, incompatible comparisons;
- task mutation, dataset tampering, invalid scoring, evaluator-version change;
- replayed creation and duplicate completion;
- budget and time limits, cancellation, tampered reports, authorization;
- determinism, configured-mode wiring, provider failures, negative controls.

CI runs `scripts/bench_smoke.py` twice on SQLite and on PostgreSQL and requires identical result digests.
