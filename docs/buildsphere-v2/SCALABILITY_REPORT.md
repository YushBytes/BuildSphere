# Rendering and query bounds

| Surface | Current bound |
| --- | --- |
| Source preview | 256 KiB input file, 120 returned lines |
| Copilot grounding | Up to 80 lines, 500 characters per line |
| Copilot history | Last 30 turns returned, four completed turns supplied as context |
| File explorer | 50 entries per page, eight file tabs |
| Snapshot comparison | Database joins, grouped counts, 50 rows per client page |
| WebGL | Selectable 150/300/600 instanced nodes and 4,000 candidate relationships |
| Learning roadmap | First 24 supported graph nodes |

The renderer draws on camera changes and resize events. Pixel ratio is capped at 1.5. Geometry, materials, controls, resize observers and the renderer are disposed on teardown. Node selection updates instance colours without rebuilding the camera.

The isolated browser fixture is distinct from real-source acceptance. GPU timing certification remains open. Large analyses now begin with the architecture view; SQL search/directory scope occurs before output bounds. City districts are packed into a square footprint rather than a distant single row.

## Synthetic import measurements

The existing performance harness was extended with a repository-size argument. Defaults stay at 40 generated Python files. Each measurement used a separate disposable SQLite database and workspace on Windows 11, Python 3.12.10 and 12 reported logical CPUs. Four worker threads processed four identical imports. This exercises cold analysis and cache reuse together.

| Generated Python files | Completed imports | Errors | Batch wall time | Import p95 |
| --- | --- | --- | --- | --- |
| 40 | 4 | 0 | 2.98 s | 2.88 s |
| 500 | 4 | 0 | 13.43 s | 13.33 s |
| 2,500 | 4 | 0 | 59.62 s | 59.52 s |

Each archive also contains two support files. All three runs held the budget limit at 50 grants from 80 concurrent reservations. Read and write workloads had zero errors. P99 is omitted because each workload has fewer than 200 samples.

The results are synthetic, in-process ASGI measurements. They exclude a network hop, browser rendering and live AI. Reports include the workload and cache behavior in [small](performance-small.json), [medium](performance-medium.json) and [large](performance-large.json).

## Real tracked-source review

A bounded archive of actual tracked source at 0b3a901 imported 476 files (3,472,648 bytes). The completed static analysis recorded 3,718 nodes and 7,467 relationships. An unintercepted desktop browser exercised city, network, architecture, flow and impact modes, source exploration and learning in 8.058 seconds total with no page errors. This is an acceptance smoke duration, not an FPS, latency percentile or GPU-capacity benchmark. See REAL_REPOSITORY_VERIFICATION.json and real-source screenshots.

The second actual source snapshot at c8bb527 contains 495 files. Unintercepted acceptance compared 19 added/30 modified files and 160 added/74 removed extracted relationships, exercised all six visualization modes and found zero page errors or failed requests. Source preview and relationship/file result lists remain bounded. Provider attempt counts stayed at two. See REAL_REVISION_VERIFICATION.json.
