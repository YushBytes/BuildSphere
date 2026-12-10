# Screenshot index

The local Playwright harness creates desktop and narrow captures of the real Understand source page. The fixture is a synthetic basket calculator imported via the actual archive API. The browser reaches the production Next build, real SQLite-backed API and separate Boom worker. The final file list and verification outcome follow below.

Edge 158.0.4370.61 used the production build at /projects/{projectId}/understand. Desktop viewport was 1440×900. The 390×844 capture used reduced-motion preferences. The version shown in the explanation is 613edef9-03b7-4834-ae81-8bf218a68120 (manifest f8c9db663238a35dc2f7fac8ea04b5a9fd4a8f5c801737ea458182002ca117be). The second version d93ddcb5-496a-4631-9011-fcac6a4efcbe changed the return expression. Its selection cleared the earlier answer. Authentication used the app's explicit development mode.

- [source-structure](screenshots/source-structure.png) (1440×900).
- [selected-source](screenshots/selected-source.png) (1440×900).
- [local-inference](screenshots/local-inference.png) (1440×900).
- [grounded-explanation](screenshots/grounded-explanation.png) (1440×900).
- [responsive-source](screenshots/responsive-source.png) (390×844).

[Browser verification](browser-verification.json) includes scoped axe results and proxy responses.

## Quality correction

The controlled Basket calculator project ran on a production Next build against disposable SQLite and the real API/worker. Desktop screenshots use 1440 × 900 and mobile screenshots use 390 × 844. The two controlled error responses are labelled below.

- [Source-confirmed HTTP route](screenshots/correction-source-confirmed-answer.png) — real extracted decorator and citation.
- [Local AI explanation and source](screenshots/correction-grounded-explanation.png) — pinned model and keyboard citation.
- [Mobile view](screenshots/correction-responsive-source.png) — actual narrow layout.
- [Unsupported runtime question](screenshots/correction-unsupported-question.png) — real server refusal.
- [Invalid citation error](screenshots/correction-invalid-citation.png) — controlled browser response, paired with independent server rejection test.
- [Local model unavailable](screenshots/correction-model-unavailable.png) — controlled browser response with actual source still loaded.
