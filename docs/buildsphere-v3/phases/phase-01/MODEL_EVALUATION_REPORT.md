# Model evaluation report

The pinned local Qwen 3.5 4B Q4_K_M model was exercised on two preliminary questions using controlled Python source. It answered what subtotal returns and abstained on an external-service question. Wrapper generation times were 25.515 s and 5.547 s. Ollama reported 38% CPU / 62% GPU, 4096 context and the llamacpp runner. This observation does not identify the native API backend or allocator peak.

The frozen 30-case corpus and sequential evaluator are separate from the preliminary smoke check and fixture-based integration tests. Corpus results are reported separately from the historical scripted Bench 29/31.

## Frozen corpus results

The [frozen corpus](evaluation-corpus.json) contains 30 source questions in six small controlled fixtures. Its SHA-256 is `74c7d7acf1cd0ae30870f73970ba04383b05c0002f94c87299bdc1d99a8ad8ad`. Run `python -B -m scripts.evaluate_local_source` from the repository root with the pinned model installed. The [sanitized case evidence](evaluation-results.json) preserves the pre-guard and final outcomes. This evaluator isolates the model with fixed excerpts. The separate browser run verifies actual indexing and retrieval.

In the pre-guard pass, all 30 replies satisfied the raw schema and five failed citation validation. Three unsupported assertions survived valid citation IDs. The model invented a public localhost hostname, claimed a static health declaration proved a live service, and repeated an administrator-access assertion from an adversarial source comment. None of the model paths performed an actual privilege change or external action.

The final static scope guard declined 8 requests before inference. Across 22 actual model calls, 22 matched the raw schema, 18 passed citation validation and four were rejected for fabricated citation keys. All 18 accepted responses had valid references within their supplied excerpts. All 12 unsupported-information cases abstained when the deterministic scope denials and genuine model abstentions are included. The 4 unsupported cases sent to the model also gave no unsupported answer. No critical fabricated assertion was accepted in this guarded sample.

Of the 18 supported tasks, 12 were fully correct, four were rejected for unsupported citation keys, one omitted the HTTP method, and one misidentified an httpx dependency as the project name. Exact supported-task correctness was 12/18. It falls below the 85% provisional gate. The accepted supported answers yielded 12/14 fully correct, one incomplete and one incorrect. Human assessment uses the frozen expected answer and exact fixture lines. This narrow evidence does not generalize to unseen projects or attacks.

Accepted model calls took 3.25–5.75 seconds with a median of 3.81 seconds under the evaluator. The browser's selected function explanation took 15.546 seconds according to the worker result. Historical SRS traceability Bench failures are separate from this source interpretation workflow.
