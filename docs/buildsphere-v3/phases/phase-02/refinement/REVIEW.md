# Phase 2 refinement review

The existing Observatory retains its graph, immutable source, evidence and local inference architecture. The refinement adjusts the camera toolbar, selected captions, evidence hierarchy, sticky desktop source inspector and list interaction states. Cinematic bevel subdivisions and cylinder segments are reduced while preserving the entity vocabulary. Selection updates recolor the previous and current entity. Caption positions are quantized to avoid redundant DOM writes. Scene replacement cancels stale camera transitions. Renderer counters expose current geometries and textures.

## Matched workload measurement

Windows, Edge 158.0.4370.61, SwiftShader software WebGL, 1440×900, DPR 1. Same controlled repository and synthetic graph before and after. Samples are short browser animation-frame intervals, so these measurements describe observed pacing and cannot establish sustained GPU performance.

| Profile | Visible entities | Before triangles | After triangles | Before p95 ms | After p95 ms |
|---|---:|---:|---:|---:|---:|
| cinematic | 185 | 42026 | 15530 | 83.3 | 66.7 |
| balanced | 140 | 1786 | 1786 | 50.1 | 50.0 |
| compatibility | 80 | 998 | 998 | 16.8 | 16.7 |

First-scene flow took 2174 ms after refinement, including version selection. Eight cinematic-to-balanced replacement cycles each returned to 10 geometries, one texture and one mounted canvas. This bounded counter check does not establish the absence of GPU-driver or long-session memory leaks. During local inference Balanced p95 was 83.3 ms.

## Browser verification

The production local API and worker analyzed the archive. Existing installed Qwen answered the source question. Static source confirmation, citation focus, cancellation, version switching, district selection, connections, three quality profiles, list fallback, controlled context loss and unavailable WebGL passed. Desktop and mobile axe checks reported zero violations. The 390×844 mobile view had no horizontal overflow.

The automated production browser script adds resource-cycle assertions. Local lint, 97 unit tests, production build and the 78-asset client scan passed. Initial npm commands were launched from the repository root and failed to find package.json, then were rerun successfully from web/.

## Visual evidence

[Overview](observatory-overview.png) · [Cinematic](cinematic-profile.png) · [Local AI](local-ai-with-source.png) · [Mobile](mobile-observatory.png) · [List fallback](list-fallback.png) · [Context loss](context-loss-recovery.png)

[Prior overview](../screenshots/observatory-overview.png) · [Baseline measurements](baseline-browser.json) · [Refined browser measurements](browser.json)

## Research and skills

The installed design-taste-frontend and playwright-cli instructions informed the refinement. Installed Next.js CSS guidance was read. Existing Phase 2 research and concepts were reviewed. Fresh references informed demand rendering, bounded updates, reduced motion and source hierarchy.

[Three.js](https://threejs.org/docs/) · [R3F scaling performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance) · [Motion accessibility](https://motion.dev/docs/react-accessibility) · [Linear](https://linear.app/)

## Acceptance and remaining work

REQUIRES ADDITIONAL PHASE 2 CORRECTIONS. This is a bounded refinement with functioning source workflows. A flagship visual transformation, broader laptop/tablet review, relationship-type visual differentiation, physical GPU and high-DPI measurements, and sustained memory profiling remain open. Software renderer p95 tails and concurrent-inference pacing remain above the target. Product-owner visual approval remains pending.

No dependencies, backend contracts or authorization paths changed. Protected local files and unrelated work remain preserved. Phase 3 remains gated. Exact publication status belongs to the external receipt in outputs/phase02-refinement.
