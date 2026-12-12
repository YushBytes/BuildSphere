# Phase 5 performance and accessibility

Measured on the local Windows/Python 3.12 review machine during concurrent regression/review work. Three uncached deterministic function passes per acquired snapshot used a warmed filesystem and one shared measurement process. These timings exclude acquisition/network, queue wait and database persistence; sampled working set is not a separate fresh-process peak for each case. No universal production target is claimed.

| Source | Files / parsed | Parse median ms | Dependencies + architecture ms | Graph ms | Sampled working-set peak MiB | Graph JSON bytes | Summary median roundtrip ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| pallets/flask | 236 / 105 | 3277.962 | 127.724 | 79.928 | 93.20 | 797498 | 26.82 |
| expressjs/express | 216 / 150 | 5616.779 | 25.004 | 102.365 | 95.05 | 1284893 | 21.70 |
| vercel/next-learn | 311 / 131 | 1184.093 | 103.689 | 31.521 | 97.08 | 571002 | 19.47 |
| fastapi/full-stack-fastapi-template | 174 / 97 | 1068.958 | 106.189 | 27.356 | 96.90 | 565753 | 20.47 |
| controlled mixed/unsupported source | 6 / 2 | 12.873 | 3.650 | 0.324 | 97.13 | 5694 | 15.69 |
| controlled 1500-file source | 1500 / 1500 | 5967.712 | 41.405 | 150.476 | 102.10 | 2456759 | 17.32 |
| user-supplied API specification | 1 / 1 | 11.494 | 0.249 | 0.154 | 105.77 | 1714 | 16.40 |

Native Edge 158.0.4370.61 final intake sample: LCP 1176 ms, CLS 0.004920, 2 observed long tasks, 236148 encoded script bytes and 0 app canvases. This is one observed local navigation, not a percentile/SLA or a universal mobile-speed guarantee. Acquisition uses no continuous WebGL scene; the existing Observatory retains its own approved renderer.

All six required viewports were inspected: 1920×1080, 1440×900, 1366×768, 1024×768, 768×1024 and 390×844. Exercised intake/results had no horizontal overflow or automated WCAG A/AA violations. A separate touch-mobile acquisition completed with WebGL unavailable and no app canvas. Keyboard traversal reached the URL input and enabled validation control; focus styling and reduced-motion behavior were checked. Automated accessibility is not a substitute for owner or assistive-technology review.

A real 1,500-file workflow was cancelled and successfully resumed. A separate genuine pending → running → completed capture delayed only the isolated worker startup, then released the real worker. Cancellation is cooperative; bounded request/parser/checkpoint latency is not instantaneous. Per-request concurrency, DNS slots, file/archive/report limits and graph pagination are documented in the architecture/security reports. The live default installation caps archives at 10 MiB, inventory at 5,000 files and API documents at 512 KiB or the lower configured file limit.

No per-file incremental indexing, cluster-scale throughput, GPU frame-rate target, database query-count budget or complete storage-garbage-collection target was established by these measurements. Existing bulk persistence and bounded read APIs are retained. Network acquisition and database/queue costs must be read from actual run task timestamps separately from pure parsing.

Raw bounded measurements: [performance JSON](evidence/performance-measurements.json); actual browser checks: [browser JSON](evidence/browser-verification.json).

The final 1,500-file run recorded 148.733 ms from durable cancellation request to persisted cancellation, followed by successful resume. An earlier separate run measured 13,182.677 ms. Cooperative lease/heartbeat/checkpoint timing varies; neither sample establishes a latency guarantee. [Durable events](evidence/lifecycle-measurements.json). Derived static facts enforce the configured report-byte limit with a 32 MiB hard ceiling before accumulation.
