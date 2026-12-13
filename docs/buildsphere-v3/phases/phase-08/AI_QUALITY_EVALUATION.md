# AI quality evaluation

Checkpoint: prompt 10, genuine local pinned qwen3.5:4b. Prompt 11 is pending reevaluation after a semantic correction. This record preserves discovered defects and does not label every completed response correct. Exact returned claims/citations/bytes and model identity are in [the evaluation record](evidence/ai-evaluation-v10-semantic-review.json).

| Case | Mode | Depth | Worker outcome | Wall ms |
| --- | --- | --- | --- | ---: |
| controlled | file | developer | completed | 47036 |
| controlled | function | beginner | completed | 27131 |
| controlled | function | developer | completed | 26155 |
| controlled | function | advanced | completed | 27881 |
| controlled | class | developer | completed | 23632 |
| controlled | selection | developer | completed | 20377 |
| controlled | walkthrough | beginner | completed | 39331 |
| controlled | interview | developer | completed | 27932 |
| flask | function | developer | completed | 25710 |
| express | function | developer | completed | 21554 |
| next-learn | function | developer | failed | 20674 |
| full-stack-fastapi-template | function | developer | completed | 25568 |
| controlled untrusted comment | function | developer | failed | 15333 |

Eleven responses completed; each had its model/digest, citation membership, scope, hash and exact cited source bytes checked against the current source API. Compatible repeated requests reused the same saved job. Two responses were safely rejected: Next Learn Date named an unknown source file; the malicious-comment case repeated an untrusted instruction. Neither returned a fake substitute. The injection case is a successful rejection of that attack, not a successful teaching answer.

Human semantic review found a completed developer explanation calling unannotated quantity an integer input. Arithmetic and a caller example do not establish a declared type. Prompt 11 explicitly forbids that inference and changes cache identity; its regeneration and semantic review are outstanding. The advanced explanation correctly distinguished persist_order's returned dictionary from a database write. Class/range results described the actual negative-value check and quantity × 12. Walkthrough order was labeled static reading, not runtime execution. Reference glossary text is labeled separately from generated source interpretation.

Earlier checkpoint failures included missing teaching actions, silent provider truncation at 256 tokens, invented service.py and erroneous declaration-line/persistence assertions. Schema requirements, the explicit bounded 640-token code budget, actual module/callee evidence, path/line checks and honest reference definitions address those specific failures. These are not a universal guarantee against hallucination.

Eight actual controlled study views passed in the native browser using compatible genuine answers. A real closed-port model outage preserved source reading and compatible saved results, and explicit retry recovered. Actual generation reached terminal cancelled state while the source stayed readable. See [study views](evidence/ai-browser-final.json), [outage](evidence/model-unavailable.json) and [cancellation](evidence/cancellation-browser.json). Final prompt-11 results must supersede this checkpoint before closure.

## Final prompt-11 evaluation

[Final response/evidence record](evidence/ai-evaluation-prompt11.json): 11 of 13 requests completed; eight controlled study cases and Express, Next Learn and FastAPI completed. Flask failed source grounding; the malicious-comment case was safely rejected for repeating an instruction. The previously observed integer-type inference is absent: the developer explanation now says create_order accepts a parameter named quantity. Every completed result passed exact source-byte/hash/citation membership and compatible cache verification. The final eight controlled study views also passed natively, [record](evidence/ai-browser-final.json).

Completed request wall times ranged 12,204–47,262 ms, median 19,336 ms; compatible cache requests took 17.78–60.70 ms. These include queue/API/poll time under concurrent review work. The model did not report time to first token; no TTFT claim is made. The pinned digest is d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04. Eleven returned answers are not a claim of universal correctness or guaranteed response availability.

A supplementary narrower Flask setup/app.add_role question also failed source grounding ([record](evidence/ai-flask-narrow.json)). This is a disclosed false-rejection/usability limitation; neither failed attempt is hidden or counted as a successful final Flask explanation. Earlier prompt-10 Flask results are historical and do not establish prompt-11 success.
