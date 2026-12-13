# Performance and accessibility

Measurements use the isolated SQLite API and local native Edge, with concurrent Qwen/browser verification. They are end-to-end local observations, not production SLOs, pure GPU timings or cross-machine guarantees. Five samples per API action are recorded; no p95 claim is made from five samples.

| Project | Action | Median ms | SQL queries (range) | Response bytes (range) |
| --- | --- | ---: | --- | --- |
| flask | root-directory | 23.343 | 7–7 | 2440–2440 |
| flask | large-source-range | 65.441 | 7–7 | 4941–4941 |
| flask | large-outline | 76.946 | 10–10 | 11820–11820 |
| flask | literal-many | 238.002 | 6–6 | 7662–7662 |
| flask | literal-none | 426.031 | 6–6 | 391–391 |
| flask | symbol | 58.883 | 6–6 | 2249–2249 |
| flask | path | 13.281 | 7–7 | 923–923 |
| express | root-directory | 15.569 | 7–7 | 2283–2283 |
| express | large-source-range | 41.003 | 7–7 | 3696–3696 |
| express | large-outline | 53.499 | 10–10 | 24748–24748 |
| express | literal-many | 362.294 | 6–6 | 7449–7449 |
| express | literal-none | 373.106 | 6–6 | 391–391 |
| express | symbol | 64.399 | 6–6 | 1429–1429 |
| express | path | 14.109 | 7–7 | 359–359 |
| next-learn | root-directory | 19.891 | 7–7 | 2183–2183 |
| next-learn | large-source-range | 28.639 | 7–7 | 4937–4937 |
| next-learn | large-outline | 30.345 | 10–10 | 3316–3316 |
| next-learn | literal-many | 253.182 | 6–6 | 3323–3323 |
| next-learn | literal-none | 286.037 | 6–6 | 390–390 |
| next-learn | symbol | 175.031 | 6–6 | 6853–6853 |
| next-learn | path | 18.863 | 7–7 | 585–585 |
| full-stack-fastapi-template | root-directory | 26.494 | 7–7 | 3454–3454 |
| full-stack-fastapi-template | large-source-range | 37.316 | 7–7 | 4814–4814 |
| full-stack-fastapi-template | large-outline | 83.793 | 10–10 | 8928–8928 |
| full-stack-fastapi-template | literal-many | 363.59 | 6–6 | 1321–2181 |
| full-stack-fastapi-template | literal-none | 308.061 | 6–6 | 390–390 |
| full-stack-fastapi-template | symbol | 381.428 | 6–6 | 8027–8027 |
| full-stack-fastapi-template | path | 19.1 | 7–7 | 407–407 |
| controlled | root-directory | 25.056 | 7–7 | 2363–2363 |
| controlled | large-source-range | 45.892 | 7–7 | 4393–4393 |
| controlled | large-outline | 47.063 | 10–10 | 820–820 |
| controlled | literal-many | 295.722 | 6–6 | 730–730 |
| controlled | literal-none | 270.255 | 6–6 | 390–390 |
| controlled | symbol | 88.644 | 6–6 | 795–795 |
| controlled | path | 18.822 | 7–7 | 341–341 |

Search and rendering have explicit budgets, lazy language modules and virtualized CodeMirror rendering. Native loaded line counts differ from rendered DOM lines. Any language load/editor constructor timestamps measure that boundary only, not paint completion. No new rendering engine or overlapping library is installed.

Six native viewports (1920/1440/1024/768/390/360) were checked with reduced motion and WebGL disabled. Initial results had no overflow/page errors; the 360 px breadcrumb target-size defect was corrected and awaits the final rebuilt check. The actual light source palette had zero WCAG A/AA axe violations. Automated checks do not replace manual usability or owner visual approval. A 15-minute navigation run is in progress; final heap samples and completion evidence must be added before closure.

## Final measured verification

[Six final layouts](evidence/responsive-final.json): zero axe WCAG A/AA violations, zero overflow and zero page errors across all six widths after narrow ancestor breadcrumbs were collapsed. Source remains available without WebGL and with reduced motion. [Light palette and reading controls](evidence/reading-controls.json) had zero axe violations; personal sequence and Focus reading passed. [Actual touch navigation](evidence/mobile-journey.json) passed.

[15-minute navigation run](evidence/stability.json): 163 samples, final sample at 899,715 ms before the final five-second wait/termination; zero page errors, one editor per page. Median source readiness 440 ms. Used heap first/last 12,047,042/34,117,502 bytes; observed minimum/maximum 12,047,042/57,282,753 bytes. This is one run with GC variability, not a proof of zero leaks. No forced-GC or pure GPU benchmark is claimed.

## Answer-visible accessibility correction

The final media audit exposed crowded citation buttons. Shared source citations now have spacing and minimum 32 px targets. [Eight actual desktop answered states](evidence/ai-answer-accessibility.json) and [two actual mobile answered states](evidence/ai-answer-mobile-accessibility.json) passed axe WCAG A/AA with zero violations. Each answer heading was also asserted inside the viewport before capture. The [final production build](evidence/build-evidence-correction.log) passed.
