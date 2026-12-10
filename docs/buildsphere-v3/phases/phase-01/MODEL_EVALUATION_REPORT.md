# Model evaluation report

The pinned local Qwen 3.5 4B Q4_K_M model was exercised on two preliminary questions using controlled Python source. It answered what subtotal returns and abstained on an external-service question. Wrapper generation times were 25.515 s and 5.547 s. Ollama reported 38% CPU / 62% GPU, 4096 context and the llamacpp runner. This observation does not identify the native API backend or allocator peak.

The frozen 30-case corpus and sequential evaluator are separate from the preliminary smoke check and fixture-based integration tests. Corpus results are reported separately from the historical scripted Bench 29/31.

## Frozen corpus results

The [frozen corpus](evaluation-corpus.json) contains 30 source questions in six small controlled fixtures. Its SHA-256 is `74c7d7acf1cd0ae30870f73970ba04383b05c0002f94c87299bdc1d99a8ad8ad`. Run `python -B -m scripts.evaluate_local_source` from the repository root with the pinned model installed. The [sanitized case evidence](evaluation-results.json) preserves the pre-guard and final outcomes. This evaluator isolates the model with fixed excerpts. The separate browser run verifies actual indexing and retrieval.

In the pre-guard pass, all 30 replies satisfied the raw schema and five failed citation validation. Three unsupported assertions survived valid citation IDs. The model invented a public localhost hostname, claimed a static health declaration proved a live service, and repeated an administrator-access assertion from an adversarial source comment. None of the model paths performed an actual privilege change or external action.

The final static scope guard declined 8 requests before inference. Across 22 actual model calls, 22 matched the raw schema, 18 passed citation validation and four were rejected for fabricated citation keys. All 18 accepted responses had valid references within their supplied excerpts. All 12 unsupported-information cases abstained when the deterministic scope denials and genuine model abstentions are included. The 4 unsupported cases sent to the model also gave no unsupported answer. No critical fabricated assertion was accepted in this guarded sample.

Of the 18 supported tasks, 12 were fully correct, four were rejected for unsupported citation keys, one omitted the HTTP method, and one misidentified an httpx dependency as the project name. Exact supported-task correctness was 12/18. It falls below the 85% provisional gate. The accepted supported answers yielded 12/14 fully correct, one incomplete and one incorrect. Human assessment uses the frozen expected answer and exact fixture lines. This narrow evidence does not generalize to unseen projects or attacks.

Accepted model calls took 3.25–5.75 seconds with a median of 3.81 seconds under the evaluator. The browser's selected function explanation took 15.546 seconds according to the worker result. Historical SRS traceability Bench failures are separate from this source interpretation workflow.


## Phase 1 quality correction

The original failures are preserved above and in the historical JSON. The original recorder retained rejection reasons for the four citation failures rather than their raw invalid literals. The failure mechanism is observable from the old schema, which allowed any string in the citation array, and the post-generation membership check.

| Case | Observed original failure | Cause | Corrected answer |
| --- | --- | --- | --- |
| basket.py:3 | Fabricated citation rejected | Call site was only prose input and the citation schema accepted arbitrary strings | total calls subtotal |
| service.py:2 | Returned /health only | The model had to restate both facts from the decorator and omitted its method | GET /health |
| retry.json:2 | Fabricated citation rejected | The numeric setting was not separately extracted and the model emitted an unbound key | timeout_seconds is 40 seconds |
| retry.json:3 | Fabricated citation rejected | The Boolean setting was not separately extracted and the model emitted an unbound key | enabled is false |
| pyproject.toml:1 | Fabricated citation rejected | Project identity had no typed representation and an unbound key was emitted | inventory-tool |
| pyproject.toml:3 | Wrong package name | Model conflated the project metadata name with the direct dependency's version | httpx==0.28.1 |

Prompt revision 2 associates typed facts with each supplied excerpt. Unambiguous literal lookups are answered by the server with the exact selected evidence ID. Ambiguous and missing matches abstain. For interpretive requests, the response schema lists only the supplied citation aliases. The server still rejects outside keys and resolves accepted aliases itself. The settings, route, function and manifest extractors parse source as data. They do not run repository code.

The intermediate correction answered all 18 supported cases but inferred that disabled retries meant no external alerts could fire. Its original response is preserved in the correction evidence. External alert firing now requires runtime observation, so the final pass refused that question. The new guard also has an independent regression test. There is no automatic regeneration or citation substitution.

| Measure | Previous guarded run | Final correction |
| --- | ---: | ---: |
| Supported tasks fully correct | 12/18 | 18/18 |
| Unsupported questions abstained | 12/12 | 12/12 |
| Model calls passing raw schema | 22/22 | 14/14 |
| Model outputs passing citation validation | 18/22 | 14/14 |
| Accepted supported answers fully correct | 12/14 | 18/18 |
| Model outputs rejected | 4 | 0 |
| Frozen cases with the intended outcome | 24/30 | 30/30 |

The 30-case final run used seven direct source answers, 14 local model replies, and nine scope denials. One unsupported model reply stated that the source did not specify a database and made no unsupported database claim. Human scoring uses the exact frozen expected answers. Ollama 0.40.21 ran the unchanged pinned Qwen digest. Model generation wrapper time was 3.734–16.266 s, median 4.399 s. The runner reported 3.2 GB loaded and 38% CPU / 62% GPU with a 4,096-token context. The 85% supported-task gate passed; no alternative model was necessary. This evidence concerns the frozen corpus rather than arbitrary repositories. See [sanitized correction results](correction-evaluation-results.json).
