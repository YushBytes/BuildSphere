# Sustained renderer stability

13 December 2026, native Edge and the corrected Three.js renderer. These are actual timed runs; they are not inferred from a quick screenshot, build or test count.

| Workload | Seconds | Samples | Actual context recoveries | Page errors | Max mounted canvases | Canvas count after exit |
|---|---:|---:|---:|---:|---:|---:|
| Cross-project / document lifecycle | 905 | 83 | 8 | 0 | 1 | 0 |
| One continuously open SPA document | 903 | 86 | 8 | 0 | 1 | 0 |

## Coverage

The cross-project run exercises actual public-project and controlled-source versions, Product/Journey/Architecture navigation, source-directory drill-down, entity selection, search, neighborhoods, quality changes, camera transitions, evidence inspection and actual WEBGL_lose_context recovery. It includes document teardown and recreation as projects change.

The separate SPA run stays in **one continuously open document**, with no page reload between samples. It uses actual mode controls, source-version selection, quality changes, feature/source inspection, bounded paths, neighborhoods and camera framing. It verifies a single performance.timeOrigin across all samples, one mounted canvas, actual context-loss/recovery and zero canvases after leaving X-Ray. This distinguishes long-lived in-place lifecycle behavior from repeated browser reloads.

The two runs complement each other; neither is misrepresented as testing every possible UI combination. The final inventory-filter/aggregate-inspector reset and non-color findings text/details are separately checked in the native browser; they do not change renderer ownership or layout coordinates.

## Observed resources

| Workload | JS heap min–max MiB after explicit GC | First → last MiB | Max geometries | Max textures |
|---|---:|---:|---:|---:|
| Cross-project / document lifecycle | 8.84–10.81 | 9.67 → 9.50 | 14 | 1 |
| One continuously open SPA document | 9.58–12.92 | 9.58 → 12.66 | 13 | 1 |

[Full cross-project samples](verification/stability.json), [full SPA samples including DOM/listener counters](verification/stability-spa.json), and [computed summary](verification/stability-summary.json) retain each source/mode/profile observation. Different scopes contain different geometry counts; differing counts are not treated as a leak by themselves. Heap observations include framework/query-cache warm-up and explicit collection, rather than pretending raw process memory is GPU memory.

## Interpretation and corrected defects

No unhandled page error occurred in these runs. Context loss was genuinely injected through the browser extension and recovered by mounting a fresh owned renderer; a status message alone was not counted as recovery. Exit cleanup was directly checked.

Manual screenshot review had previously found a cold loading scope with empty infinite camera bounds. Finite framing, invalid-pose protection, actual frustum-center checks and a delayed-query regression corrected it before these final runs. Visible caption bounds and the sticky, opaque development warning were separately inspected across six viewports.

Stable/ bounded heap, geometry, texture, canvas and DOM observations support this tested lifecycle. They do **not** prove the absence of every GPU-driver leak, certify unlimited running time or establish universal 60 FPS. The RX 5500M was not the selected measured renderer; native AMD Radeon integrated graphics and explicit SwiftShader performance are reported separately.

Matched SPA Architecture observations at iterations 18, 36, 54 and 72 retained 1,199 DOM nodes, 489–491 JavaScript listeners and 11 geometries. First/last observations of different modes are not falsely compared as identical scenes.
