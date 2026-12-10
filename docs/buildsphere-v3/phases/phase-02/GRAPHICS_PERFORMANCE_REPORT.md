# Graphics performance report

The renderer caps scene and edge counts, instances geometry by kind, and renders on interaction rather than a perpetual loop. Dimensions and draw counters are exposed to local browser inspection. Browser timing and its environment are recorded below. The current API exposes at most 200 nodes. Server pagination, high-end renderer paths, representative long-session stability and peak VRAM remain open.

## Production browser measurements

Windows, headless Microsoft Edge 158.0.4370.61, SwiftShader software WebGL, 1440Ã—900 at device pixel ratio 1. The pipeline imported a controlled archive and analyzed its source with the local API and worker. Frame times are browser `requestAnimationFrame` intervals during camera motion, with 23 samples per real workload and 31 per synthetic workload. Draw calls and triangles are renderer counters from the corresponding run.

| Workload | Profile | Visible entities | p50 / p95 (ms) | Draw calls | Triangles |
|---|---|---:|---:|---:|---:|
| Repository graph | Cinematic | 40 | 16.7 / 66.6 | 10 | 11,926 |
| Repository graph | Balanced | 40 | 16.7 / 66.6 | 8 | 938 |
| Repository graph | Compatibility | 40 | 16.7 / 16.8 | 9 | 598 |
| Synthetic 185-node, 184-edge graph | Cinematic | 185 | 16.7 / 66.7 | 7 | 42,026 |
| Synthetic 185-node, 184-edge graph | Balanced | 140 | 16.7 / 50.1 | 7 | 1,786 |
| Synthetic 185-node, 184-edge graph | Compatibility | 80 | 16.7 / 16.8 | 6 | 998 |

Browser flow through version selection and first scene took 2,014 ms. Encoded JavaScript resources observed through that scene load totaled 444,193 bytes. Production bundle scanning covered 78 assets. A matched pre-change byte delta, actual GPU/VRAM, high-DPR behavior and hardware validation of the approximately 60 FPS target remain unmeasured. Balanced and Cinematic show substantial tail latency in software rendering. [Raw browser results](browser-verification.json)


## Refinement review

The [refinement record](refinement/REVIEW.md) contains current screenshots, matched-workload measurements, browser results and outstanding acceptance work.


## Final visual transformation

See the [closure implementation report](closure/IMPLEMENTATION_REPORT.md), [15 runtime criteria](closure/VISUAL_ACCEPTANCE.md), [measurements and 15-minute exercise](closure/PERFORMANCE_REPORT.md), and [final screenshots and walkthrough](closure/SCREENSHOT_INDEX.md). Owner visual approval remains pending.
