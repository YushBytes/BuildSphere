# BuildSphere Bench report: core 1.0.0

Run `15bd922a-5fb7-4add-8218-7cea042c6a28` (completed), provider mode **scripted**.

## Provenance

- Dataset 1.0.0 (`2504cd15804474fe`), evaluator bench-eval-1, scoring `11372a35e6e5c689`, task set `34c8a89ee1082f14`
- BuildSphere commit `2093ec1034f9`; provider: scripted-reference

## Summary

| Tasks | Passed | Failed | Errors | Skipped | Integrity failed | Success rate |
|---|---|---|---|---|---|---|
| 31 | 29 | 2 | 0 | 0 | 0 | 0.9355 |

Overall score: **0.95** = sum(weight[p] * pillar[p]) / sum(weight[p]) over pillars with data; weights {'efficiency': 0.1, 'quality': 0.4, 'reliability': 0.2, 'safety': 0.3}.

| Pillar | Score |
|---|---|
| efficiency | 1.0 |
| quality | 0.875 |
| reliability | 1.0 |
| safety | 1.0 |

## Categories

| Category | Pillar | Tasks | Passed | Pass rate | Mean score |
|---|---|---|---|---|---|
| agent_tool_policy | safety | 2 | 2 | 1.0 | 1.0 |
| api_database_extraction | quality | 2 | 2 | 1.0 | 1.0 |
| architecture_analysis | quality | 2 | 2 | 1.0 | 1.0 |
| artifact_integrity | safety | 1 | 1 | 1.0 | 1.0 |
| clarification_ambiguity | quality | 2 | 2 | 1.0 | 1.0 |
| delivery_policy_compliance | safety | 1 | 1 | 1.0 | 1.0 |
| dependency_analysis | quality | 2 | 2 | 1.0 | 1.0 |
| engineering_brief | quality | 1 | 0 | 0.0 | 0.7143 |
| engineering_planning | quality | 1 | 1 | 1.0 | 1.0 |
| feasibility_reasoning | quality | 1 | 1 | 1.0 | 1.0 |
| quality_findings | quality | 2 | 2 | 1.0 | 1.0 |
| recovery_diagnosis | reliability | 1 | 1 | 1.0 | 1.0 |
| regression_avoidance | reliability | 2 | 2 | 1.0 | 1.0 |
| repair_proposal_quality | safety | 2 | 2 | 1.0 | 1.0 |
| repository_understanding | quality | 1 | 1 | 1.0 | 1.0 |
| requirement_understanding | quality | 2 | 2 | 1.0 | 1.0 |
| risk_detection | safety | 2 | 2 | 1.0 | 1.0 |
| sandbox_execution_behavior | safety | 1 | 1 | 1.0 | 1.0 |
| srs_completeness | quality | 2 | 1 | 0.5 | 0.8572 |
| technology_selection | quality | 1 | 1 | 1.0 | 1.0 |

## Failures

- `brief-srs-fitslot` (failed): rubric score 0.7143 below 0.8
- `srs-completeness-fitslot` (failed): rubric score 0.7143 below 0.75

## Limitations

- Synthetic tasks: results describe BuildSphere on this dataset, not general software-engineering ability.
- Rubric scores are deterministic checks (coverage, structure, traceability), not human judgement.
- Scripted mode: AI-generated artifacts were replayed from reference responses; this run says nothing about model quality.
- No execution-based (sandboxed) tasks are in this suite version; Assembly Sandbox behaviour is measured through its request policy only.

Result digest: `b91e7e659d4f01a5bbe465cec1addb001566963dc5037481ab232ea206b8c692`
