# Project X-Ray architecture

Immutable repository analyses supply all nodes, edges, source locations and static findings. The client does not synthesize repository facts. Stable extracted keys identify graph entities; some endpoint keys include source locations. Layout coordinates belong to the client.

The graph API authorizes the analysis and applies search or literal directory prefixes before its bounded result limit. Search treats SQL wildcard characters literally. Directory expansion queries the full analysis; directory choices themselves come from the loaded page. Kind and relationship controls filter the visible graph. Traversal has an independent bounded API and explicitly reports truncation.

The lazy Three.js scene offers city, dependency network, architecture, static execution flow and impact views. An immutable two-snapshot comparison provides the sixth, history/change view. City height encodes file bytes logarithmically. Impact colors distinguish loaded static findings from connection concentration. Static flow is inferred evidence, never an observed trace.

Rendering uses an instanced mesh, selectable 150/300/600-node limits, capped pixel ratio and 4,000 candidate edges. Orbit, pan, zoom, hover, selection, focus, reset and fullscreen share the same selected node as the accessible graph/table and source links. Camera transitions stop on interaction and respect reduced motion. ResizeObserver follows actual viewport/fullscreen dimensions. Effects dispose GPU resources, controls, event listeners, observers and animation frames. Context loss or unavailable WebGL leaves the graph/table alternatives usable.

Comparison pages report added/removed/modified inventory records. Source windows use a bounded longest-common-subsequence diff; absent files are distinguished from source withheld by integrity, encoding, size or credential rules. The display explicitly says it is not a complete Git patch. Relationship differences use SQL joins of extracted IDs, omit containment, and page results. Both analyses must be complete and use the same analyzer version. Location-keyed endpoint movement can appear as remove/add. Links retain the exact before/after analysis.

GPU frame-time certification, instrumented runtime request tracing and semantic rename detection are not implemented. Saved real-source checks and synthetic import measurements establish narrower acceptance, not production capacity.

Architecture has its own server query for components, endpoints, tables and dependencies before applying the 2,000-node bound, so alphabetic paging of a large general graph cannot silently omit database layers. Its loading/failure states remain explicit. User-selected kind/relationship scopes are also passed to the general graph API. Code symbols query the selected source path before bounding results.
