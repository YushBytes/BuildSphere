# Performance and accessibility

Actual Windows local review: AMD Ryzen 5 5600H, 6 cores/12 threads, 15.35 GiB RAM. Native Edge 158.0.4370.61; WebGL 2 via `ANGLE (AMD, AMD Radeon(TM) Graphics (0x00001638) Direct3D11 vs_5_0 ps_5_0, D3D11)`. The machine also reports an RX 5500M, but the browser's observed renderer is the integrated AMD adapter. Three.js's existing balanced, on-demand renderer was used. No physical-GPU FPS or production SLA is inferred.

Three sequential warm loopback samples per operation, isolated existing SQLite database; representative four public snapshots. These are actual payload/query counts, not repository-size estimates.

| Project | Operation | Median ms | Response bytes | SQL queries |
|---|---|---:|---:|---:|
| flask | understanding | 47.45 | 72469 | 18 |
| flask | selected-evidence | 12.14 | 1148 | 9 |
| flask | bounded-semantic | 22.03 | 17704 | 12 |
| express | understanding | 51.52 | 65112 | 18 |
| express | selected-evidence | 17.21 | 915 | 9 |
| express | bounded-semantic | 22.72 | 15660 | 12 |
| next-learn | understanding | 41.87 | 66380 | 18 |
| next-learn | selected-evidence | 12.54 | 1384 | 9 |
| next-learn | bounded-semantic | 17.68 | 22836 | 12 |
| full-stack-fastapi-template | understanding | 64.78 | 107642 | 18 |
| full-stack-fastapi-template | selected-evidence | 16.18 | 1417 | 9 |
| full-stack-fastapi-template | bounded-semantic | 19.64 | 24025 | 12 |

## Actual graphical work

Review-only rAF wrappers retained callbacks that issued WebGL draw submissions during camera/zoom navigation, while real local inference ran concurrently. This measures CPU callback/render submission and label work, not asynchronous GPU completion or continuous FPS. Instrumentation adds small overhead. Cold compilation outliers are retained.

| Project / viewport | Samples | Median ms | p95 ms | Max ms | Observed JS heap MiB |
|---|---:|---:|---:|---:|---:|
| flask / 1440px | 50 | 0.90 | 3.10 | 254.20 | 14.29 |
| express / 1440px | 49 | 0.60 | 2.00 | 51.00 | 23.85 |
| express / 390px | 53 | 0.60 | 3.20 | 63.50 | 28.43 |

The imported Flask overview rendered 120 actual excerpt entities from 1334 stored entities with 12 draw calls, 3010 triangles, 11 geometries and one texture in the sampled frame. Larger Express navigation was exercised against 2569 stored entities, with bounded rendering and full stored-graph search alternatives. Resource counts are sampled browser renderer state, not OS-wide GPU memory.

## Accessibility and page behavior

Six actual viewports, unchanged WCAG A/AA axe rules, no document overflow:

| Viewport | Observed LCP ms | CLS | Long tasks | Axe violations | Overflow |
|---|---:|---:|---:|---:|---|
| 1920×1080 | 496 | 0.1036 | 2 | 0 | no |
| 1440×900 | 588 | 0.1122 | 2 | 0 | no |
| 1366×768 | 356 | 0.1147 | 2 | 0 | no |
| 1024×768 | 360 | 0.1354 | 2 | 0 | no |
| 768×1024 | 352 | 0.1031 | 2 | 0 | no |
| 390×844 | 320 | 0.0067 | 2 | 0 | no |

These warm local page observations are not lab score or Core Web Vitals certification. Cached script transfer size can be zero and is not the bundle size. Desktop/tablet CLS around 0.10–0.14 reflects asynchronous content expansion and remains a layout-stability improvement opportunity; do not claim a <0.1 target was met. First-render outliers likewise preclude a universal frame-time claim.

Keyboard focus, scrollable source regions, responsive controls, reduced-motion preference, native mobile touch and WebGL-unavailable source/list alternatives were exercised. Source inspection remains useful without the model or 3D. Initial regression findings—unfocusable scrolling source, ambiguous depth label and a missing aria-controls target—were corrected without weakening assertions.

Compatible saved-only cache probes returned the same completed job, not a new inference. Measured cancellation: 14211.838 ms from cancel request through terminal `cancelled` (initial state `running`). Cancellation is cooperative; no immediate-stop SLA is claimed. Native browser rAF scheduling remained responsive during inference; it is not an FPS benchmark. Model TTFT is unavailable with the current nonstreaming adapter.

Full samples, query counts, cache checks, hardware and resource data: [measurement record](evidence/performance.json). No unmeasured target is marked achieved.
