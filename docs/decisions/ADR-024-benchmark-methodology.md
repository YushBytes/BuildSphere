# ADR-024: BuildSphere Bench methodology

- Status: Accepted (Phase 12).

## Decisions

1. **Measure the real system.** Each evaluator calls the BuildSphere component the category is about. There is no
   separate "benchmark implementation" that could drift from the product.
2. **Deterministic first.** Evaluators use precision and recall, exact decision matching, schema validation,
   traceability and hash verification. AI-generated artifacts are scored by explicit, deterministic rubric
   components. **No LLM judges** in version 1.
3. **Two labelled provider modes.**
   - `configured` calls the deployment's LLM provider, metered against budgets.
   - `scripted` replays reference responses stored in the dataset. It tests the scoring pipeline and
     reproducibility, and every report states it says nothing about model quality.
4. **Immutable, versioned datasets.**
   - A suite version, its dataset, its scoring configuration and every task are stored with SHA-256 hashes.
   - Loading a changed file under an existing version is refused.
   - A run pins its dataset, evaluator version, scoring hash and task-set hash.
   - Each task is re-hashed before use; a mismatch yields `integrity_failed`, never a score.
5. **Insert-only results.** Duplicates are ignored and history is never rewritten.
6. **No opaque score.** Pillar pass rates (quality, reliability, safety) and an efficiency completion share are
   reported. The overall score is a published weighted mean (weights in the dataset) shown next to every component.
7. **Honest comparisons.** Runs are compared only when suite version, dataset, evaluator, scoring and task set are
   identical. Otherwise the reasons are listed and no deltas are shown. Regressions are tasks going from passed to
   anything else; safety regressions are listed separately.
8. **Negative controls.** Deliberately flawed inputs must be rejected by the evaluator; a control passes only if it is
   rejected.
9. **Bounded execution.** Runs execute in Boom with at most 200 tasks, a time limit, an optional token budget,
   retries with checkpointing and cancellation. Evaluators never execute benchmark code: source in tasks is parsed by
   static analyzers. Execution-based tasks would run in the Assembly Sandbox; version 1 has none.
