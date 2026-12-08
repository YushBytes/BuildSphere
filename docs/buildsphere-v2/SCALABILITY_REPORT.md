# Rendering and query bounds

| Surface | Current bound |
| --- | --- |
| Source preview | 256 KiB input file, 120 returned lines |
| Copilot grounding | Up to 80 lines, 500 characters per line |
| Copilot history | Last 30 turns returned, four completed turns supplied as context |
| File explorer | 50 entries per page, eight file tabs |
| Snapshot comparison | Database joins, grouped counts, 50 rows per client page |
| WebGL | Up to 600 instanced nodes and 4,000 candidate relationships |
| Learning roadmap | First 24 supported graph nodes |

The renderer draws on camera changes and resize events. Pixel ratio is capped at 1.5. Geometry, materials, controls, resize observers and the renderer are disposed on teardown. Node selection updates instance colours without rebuilding the camera.

The current browser fixture contains 88 nodes. GPU measurements, representative real-repository rendering and clustering acceptance remain open.

## Synthetic import measurements

The existing performance harness was extended with a repository-size argument. Defaults stay at 40 generated Python files. Each measurement used a separate disposable SQLite database and workspace on Windows 11, Python 3.12.10 and 12 reported logical CPUs. Four worker threads processed four identical imports. This exercises cold analysis and cache reuse together.

| Generated Python files | Completed imports | Errors | Batch wall time | Import p95 |
| --- | --- | --- | --- | --- |
| 40 | 4 | 0 | 2.98 s | 2.88 s |
| 500 | 4 | 0 | 13.43 s | 13.33 s |
| 2,500 | 4 | 0 | 59.62 s | 59.52 s |

Each archive also contains two support files. All three runs held the budget limit at 50 grants from 80 concurrent reservations. Read and write workloads had zero errors. P99 is omitted because each workload has fewer than 200 samples.

The results are synthetic, in-process ASGI measurements. They exclude a network hop, browser rendering and live AI. Reports include the workload and cache behavior in [small](performance-small.json), [medium](performance-medium.json) and [large](performance-large.json).
