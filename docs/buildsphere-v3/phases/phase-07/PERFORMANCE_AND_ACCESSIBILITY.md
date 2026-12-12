# Performance and accessibility

## Matched graph-query benchmark

Five executions per algorithm/workload, disposable in-memory SQLite, controlled source graph, outgoing depth two, identical selected node set and maximum 2,000 retrieved nodes. The baseline is an explicitly reconstructed per-node traversal reference, not a claim that the entire historical application was benchmarked unchanged. The new service serializes actual node views. This comparison concerns query cost, not rendered FPS.

| Stored synthetic nodes | Matched retrieved nodes | SQL statements before → after | Median ms before → after |
|---:|---:|---:|---:|
| 100 | 100 | 100 → 4 | 23.21 → 4.61 |
| 500 | 500 | 500 → 6 | 180.17 → 25.84 |
| 1000 | 1000 | 1000 → 8 | 479.17 → 35.67 |
| 2500 | 2000 | 2000 → 13 | 1951.30 → 99.88 |
| 10000 | 2000 | 2000 → 13 | 8739.25 → 313.52 |

[Raw samples](verification/query-benchmark.json) distinguish stored/retrieved/visual budgets. Real-project API measurements use seven requests each for hierarchy, entity retrieval and depth-three neighborhoods; [records](verification/real-project-verification.json) include payload bytes and query counts. Counts include actual auth/context SQL overhead. Hierarchy is SQL-side; its cost still grows with inventory and graph size.

## Actual layout computation

Node v24.18.1, actual transpiled layout implementation, forty executions per controlled input, Cinematic profile, no fabricated graph metrics. Cold observations are retained, including an outlier in the smallest workload. Inputs above 200 nodes stress selection/layout bookkeeping; they are not claims that the browser renders all those nodes at once.

| Input nodes | Visible nodes | p50 ms | p95 ms | p99 ms |
|---:|---:|---:|---:|---:|
| 100 | 100 | 0.096 | 1.032 | 11.201 |
| 500 | 200 | 0.230 | 0.469 | 0.504 |
| 1000 | 200 | 0.510 | 0.826 | 1.356 |
| 2500 | 200 | 0.750 | 1.320 | 1.413 |
| 10000 | 200 | 3.381 | 5.454 | 7.258 |

## Browser frame intervals

Native Edge, 1440 × 900, four seconds of animation-frame sampling while exercising camera drags; separate contexts for requested device scale factors one and two. Quality profiles cap the actual DPR. Each scenario records first-scene wall time, CPU render callback, draw calls, triangles and resource counts in [raw results](verification/graphics-benchmark.json). Other local verification browsers were active; results represent this measured local workload, not isolated universal GPU limits.

| Renderer | Device scale | Profile | Rendered / in-camera centers | Actual DPR | p50 / p95 / p99 frame interval ms |
|---|---:|---|---:|---:|---|
| AMD Radeon / ANGLE | 1 | cinematic | 200 / 200 | 1 | 16.7 / 16.9 / 17.3 |
| AMD Radeon / ANGLE | 1 | balanced | 140 / 140 | 1 | 16.7 / 16.8 / 17.2 |
| AMD Radeon / ANGLE | 1 | compatibility | 80 / 80 | 1 | 16.7 / 16.8 / 16.8 |
| AMD Radeon / ANGLE | 2 | cinematic | 200 / 200 | 2 | 16.7 / 16.8 / 17.1 |
| AMD Radeon / ANGLE | 2 | balanced | 140 / 140 | 1.25 | 16.7 / 16.8 / 16.9 |
| AMD Radeon / ANGLE | 2 | compatibility | 80 / 80 | 1 | 16.7 / 16.9 / 17.1 |
| SwiftShader | 1 | cinematic | 200 / 200 | 1 | 16.7 / 50.0 / 66.6 |
| SwiftShader | 1 | balanced | 140 / 140 | 1 | 16.7 / 33.4 / 49.9 |
| SwiftShader | 1 | compatibility | 80 / 80 | 1 | 16.7 / 33.4 / 50.0 |
| SwiftShader | 2 | cinematic | 200 / 200 | 2 | 16.7 / 100.0 / 116.7 |
| SwiftShader | 2 | balanced | 140 / 140 | 1.25 | 16.7 / 50.0 / 66.6 |
| SwiftShader | 2 | compatibility | 80 / 80 | 1 | 16.7 / 33.4 / 50.1 |

The native renderer is **ANGLE AMD Radeon(TM) Graphics, Direct3D11**, verified from WebGL, not inferred from an installed adapter name. A Radeon RX 5500M is also installed but was not the selected renderer; no discrete-GPU benchmark is claimed. Software scenarios identify **SwiftShader/Subzero** explicitly. [Adapter/driver inventory](verification/gpu-hardware.json) is separate from actual renderer identification.

Native scenarios approach the display's 16.7 ms interval in this workload. Software rendering has slower tail intervals. No universal 60 FPS claim, GPU-completion timing, 2,500-node simultaneous rendering claim or equivalence between different visible profiles is made. The callback duration is CPU render submission/bookkeeping; requestAnimationFrame intervals are scheduling observations, not timer-query GPU completion.

## Responsive/accessibility verification

Actual native-browser checks at 1920×1080, 1440×900, 1366×768, 1024×768, 768×1024 and 390×844 found zero document horizontal overflow and zero axe violations under WCAG 2 A/AA, 2.1 AA and 2.2 AA tags. Keyboard selection, visible focus, reduced motion, source evidence, context-loss recovery and structured alternatives were exercised. [Mobile evidence](verification/mobile-fallback.json) additionally records actual touch/tap source selection and initial WebGL unavailability. These checks supplement, rather than replace, human visual/accessibility review.

The owner retains final visual approval. See [runtime screenshots](SCREENSHOT_INDEX.md) and [stability](SUSTAINED_STABILITY_REPORT.md).

## Measured layout shift

Twelve native cold-context observations (Flask and the longer FastAPI repository identity, all six viewports), excluding recent-input shifts, ranged from 0.0005 to 0.0137. A 1.5-second settling window followed verified in-camera rendering and local font readiness. These are route-load observations, not a universal CLS guarantee or a matched rerun of Phase 6. [Raw measurements](verification/layout-shift.json).
