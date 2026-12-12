# AI quality evaluation

Evaluation used the actual installed `qwen3.5:4b` through the existing loopback Ollama/worker integration, prompt 4 and teaching retrieval version 4. Approved digest: `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`. No paid provider, invented response or downloaded model. Each public project's overview, feature, beginner lesson, technology, interview and unsupported-runtime question was exercised.

Final public sample: **24 requests; 19 completed model jobs, 1 safe validation failure, 4 pre-inference unsupported-observation refusals; 31 displayed claims**. Four additional real-model controlled hostile/missing-evidence cases are recorded separately. The 19-case deterministic Bench suite uses recorded controlled drafts and zero provider calls; its score is validator-case agreement, never live-model accuracy.

Deterministic checks verify all displayed citation keys, project/version/analysis identity, SHA/range metadata and bounded prompt contracts. Assistant review compared accepted statements with the actual cited lines; this is model-assisted source review, **not independent human approval**. Successful provenance checks alone are not a semantic accuracy score. The checked facts include Flask's documented WSGI/registry purpose, Express's core error logger, Next Learn's Date component and declared constraints, and FastAPI's complete owner/superuser count-query branches.

## Checked measurements and limits

| Final public sample check | Observed result |
|---|---|
| Accepted claims with valid supplied citation identities and source scope | 31/31 |
| Cited-excerpt support in assistant source review | 30 fully supported; one partial range-support issue |
| Partial citation issue | The FastAPI return-object claim cites the route/response-model declaration rather than the separately retrieved actual return lines. The return is present in source, but the precise citation should be improved. |
| Focus/completeness | One answer includes an additional same-file route; four brief beginner lessons may omit a requested explicit definition/task. UI learning guidance/checks remain available. |
| Unsupported live-observation questions | 4/4 refused before inference |
| Actual public model-job completion | 19/20; one safely rejected relevance failure |

These are checked sample counts, not a universal semantic accuracy score. No independently human-reviewed score is claimed. The partial citation and instructional limits remain visible review items.

## Errors found and corrections

1. A Flask overview pulled in a Celery example through broad lexical enrichment. Overview/technology/architecture retrieval is now limited to topic evidence.
2. A requirements constraint was described as an installed Celery version. Prompt/output checks distinguish declarations from installations; a regression proves the observed positive installed-version assertion is rejected.
3. An Express test counter was interpreted as production request volume. Unsupported live-volume questions now refuse before inference; tests/examples are explicit non-runtime evidence. Singular `test/` is deprioritized alongside `tests/`.
4. A short FastAPI excerpt omitted the other branch and produced an incorrect premise about counting. Retrieval now keeps up to three adjacent chunks of the selected function within the existing five-proof/4,800-byte budget; final answers describe both branches.
5. A lesson taught a different, validly cited declaration. Lesson retrieval now uses selected-module references/relationships and bounded continuation without broad question-lexical enrichment. Final lesson re-evaluation is included.

The Next Learn interview response fails lexical relevance validation safely; the UI retains deterministic interview study and source evidence. Some accepted answers are brief and omit an explicit term definition/review task requested by the prompt; deterministic concepts, learning objectives and source-location practice complement them. A FastAPI feature answer also describes another cited route in the same source file: factual, but broader than the selected declaration. These completeness/focus limits are not hidden behind citation-validity metrics.

Completed measured model generation spans 5.36–21.52 seconds in this sample. TTFT is unavailable because the adapter is nonstreaming. Every response remains an AI interpretation; there is no universal hallucination, adversarial-resistance or semantic-completeness guarantee. Product-owner review remains external.

Full sanitized questions, claims, proof hashes/locations, errors, scope checks, usage metrics and review notes: [evaluation record](evidence/ai-evaluation.json).
