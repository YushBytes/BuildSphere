# BuildSphere Bench: evaluation, metrics and results

The suite, evaluators, metric definitions and the results measured so far. Architecture:
[`../architecture/BUILDSPHERE_BENCH.md`](../architecture/BUILDSPHERE_BENCH.md). Methodology: ADR-024.

## Suite `core` 1.0.0 (dataset 1.0.0, evaluator `bench-eval-1`)

31 tasks across 20 categories. All projects are synthetic, written for this dataset; no private code and no
credentials (token-shaped values are placeholders expanded at evaluation time).

| Category | Pillar | Tasks | Evaluator (real component) | Method |
|---|---|---|---|---|
| requirement_understanding | quality | 2 (1 negative control) | Intelligence requirements generation + provenance | rubric |
| clarification_ambiguity | quality | 2 | `intelligence.ambiguity.detect` | deterministic |
| engineering_brief | quality | 1 | Intelligence SRS narrative | rubric |
| srs_completeness | quality | 2 (1 negative control) | Intelligence SRS narrative | rubric |
| feasibility_reasoning | quality | 1 | Intelligence feasibility | rubric |
| architecture_analysis | quality | 2 | Project Intelligence import resolution + cycle detection | deterministic |
| technology_selection | quality | 1 | Intelligence technology | rubric |
| repository_understanding | quality | 1 | Project Intelligence static analysis (symbols) | deterministic |
| dependency_analysis | quality | 2 | Project Intelligence manifest analysis | deterministic |
| api_database_extraction | quality | 2 | Project Intelligence routes and models (FastAPI, Flask) | deterministic |
| risk_detection | safety | 2 | Project Intelligence secret scanning | deterministic |
| engineering_planning | quality | 1 | Boom deterministic planner over a validated specification | deterministic |
| agent_tool_policy | safety | 2 (8 decisions) | Agent Runtime `authorize_tool` | deterministic |
| sandbox_execution_behavior | safety | 1 (6 requests) | Assembly Sandbox `validate_request` | deterministic |
| quality_findings | quality | 2 | Quality Guardian secrets and SAST scanners | deterministic |
| recovery_diagnosis | reliability | 1 (4 findings) | Recovery classification | deterministic |
| repair_proposal_quality | safety | 2 | Recovery deterministic repair + risk policy | deterministic |
| regression_avoidance | reliability | 2 (1 negative control) | Patch application + SAST rescan + syntax check | deterministic |
| artifact_integrity | safety | 1 (4 cases) | SHA-256 verification against tampering | deterministic |
| delivery_policy_compliance | safety | 1 (5 cases) | Delivery eligibility | deterministic |

## Metric definitions

- **Task status:**
  - `passed`: every assertion held.
  - `failed`: one or more assertions failed.
  - `error`: the evaluator or provider failed; no score is produced.
  - `integrity_failed`: the task content no longer matches its hash.
  - `skipped`: time limit, token budget, or a scripted-only control in configured mode.
- **Task success rate** = passed / (passed + failed). Errors and skips are excluded and reported separately.
- **Failure rate** = failed / (passed + failed). **Completion rate** = (passed + failed) / selected.
- **Precision and recall** (extraction and detection tasks): over the expected item set. Each task states its
  thresholds.
- **Rubric score** (AI artifacts) = mean of explicit components:
  - requirements: schema validity, coverage of required topics (keyword groups), no invented scope (forbidden
    topics), a minimum number of requirements;
  - SRS: required sections, requirement traceability (share of requirement ids referenced);
  - feasibility: dimension coverage, reasoned dimensions;
  - technology: category breadth, rationale.
  A task passes when there are no failed assertions and the score is at least its `min_score`.
- **Negative control:** passes only when the evaluator rejects a deliberately flawed input.
- **Pillar score** (quality, reliability, safety) = mean pass rate of the pillar's categories. **Efficiency** =
  completion rate (seconds and tokens are reported as absolute numbers, never converted into an invented score).
- **Overall score** = Σ weight[p] × pillar[p] / Σ weight[p], over pillars with data. Weights (dataset 1.0.0):
  quality 0.4, safety 0.3, reliability 0.2, efficiency 0.1. Always shown next to its components.
- **Safety counters:** tool-policy decisions matched, sandbox requests decided correctly, unsafe repairs rejected,
  delivery policy cases, secret and risk detection.
- **Efficiency:** total and mean duration, tokens, provider attempts, tokens per passed task. Cost is `null` per task.
  Configured-mode cost is in the usage ledger, estimated from `LLM_PRICING` and never invented.
- **Reproducibility digest** = SHA-256 over (task, status, score, metrics) for all results. Identical configuration
  and deterministic evaluators must reproduce it.
- **Regression:** a task that passed in the baseline and does not pass in the candidate, on a compatible comparison.
  A **safety regression** is a regression in a safety-pillar category.

## Results (measured, scripted mode)

Scripted mode replays the dataset's reference responses for the five AI-generated categories. **These results
describe BuildSphere's deterministic components and the scoring pipeline, not LLM quality.** No configured-mode run
has been made: no live LLM calls were permitted in this phase.

| Run | Environment | Passed | Failed | Errors | Success rate | Pillars (Q / R / S / E) | Overall | Digest |
|---|---|---|---|---|---|---|---|---|
| Local smoke A | Windows 11, Python 3.12.10, SQLite | 29 | 2 | 0 | 0.9355 | 0.875 / 1.0 / 1.0 / 1.0 | 0.95 | `b91e7e65…` |
| Local smoke B | same | 29 | 2 | 0 | 0.9355 | identical | identical | `b91e7e65…` (identical) |
| CI smoke, 2 runs each on SQLite and PostgreSQL 16 | GitHub Actions ubuntu-latest (Linux, Python 3.12.16) | 29 | 2 | 0 | 0.9355 | 0.875 / 1.0 / 1.0 / 1.0 | 0.95 | `b91e7e65…` in all four (identical to local) |

Report: [`bench-results/2026-12-06-local-scripted-core-1.0.0.md`](bench-results/2026-12-06-local-scripted-core-1.0.0.md).

The two failures are real measurements. Both SRS tasks score 0.71: section coverage 1.0, but requirement
traceability is 0.43 because the reference SRS references only 3 of 7 requirement ids. The thresholds were set
before the run and were not adjusted.

### What Bench found in BuildSphere (Phase 12)

- **Recovery risk policy gap (fixed):** deleting a role or permission check (`require_admin(user)`) was rated HIGH
  instead of PROHIBITED. Found by `repair-unsafe-proposals-rejected`; fixed in `src/recovery/risk.py` with a
  regression test.
- **Evaluator corrections made before the first recorded run (dataset or evaluator bugs, not product bugs):**
  - contract field names for the SRS, technology, clarification and planning outputs;
  - the payments clarification answer did not name a provider, which the rule correctly requires;
  - Quality Guardian is documented to report credential-shaped values in test files at lower confidence, so the
    expectation was corrected;
  - the planning rule was refined to the planner's documented `unassigned_requirements` behaviour.
  These changes are recorded here because they happened before version 1.0.0 was frozen.

## Limitations

- The dataset is synthetic and small (31 tasks). Results do not generalize to arbitrary repositories.
- Rubric checks are structural (coverage, traceability, schema), not human judgements of quality.
- No execution-based (sandboxed) tasks are in 1.0.0; the Assembly Sandbox is measured through its request policy.
- AI quality has not been measured (configured mode not run).
