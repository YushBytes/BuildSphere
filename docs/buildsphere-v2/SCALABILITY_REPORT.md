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

The current browser fixture contains 88 nodes. Representative large-repository latency, memory, GPU measurements and clustering acceptance remain open. Rendering bounds establish resource limits, with no claim of production load certification.
