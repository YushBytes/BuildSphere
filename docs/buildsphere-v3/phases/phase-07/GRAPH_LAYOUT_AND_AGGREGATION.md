# Layout and aggregation

Architecture starts with SQL-derived inventory path groups rather than transferring the entire stored graph. A group is explicitly a directory/file grouping, never proof of a deployed service. Categories default to source, database, dependencies, configuration, build and infrastructure. Tests, documentation, generated assets and example projects require explicit inclusion. Example path matching is case-sensitive.

Group counts include actual inventory files/bytes and actual graph entity-kind counts. A glyph summarizes one stored entity kind inside a source boundary. Its label states the entity count and derived nature. It is not assigned a real graph entity ID. Selecting a directory requests its children; selecting the direct-file grouping opens individual source entities. Up to 24 source boundaries are drawn in the overview; the navigator exposes the bounded group response, up to 100 groups. Additional aggregate counts are disclosed.

Directed aggregate edges count real stored edges whose endpoints resolve to paths within the selected inventory scope. Structural CONTAINS edges are omitted from this summary. Self-group relationships remain inspectable in the aggregate list without rendering a misleading external loop. Each aggregate has an inspection request returning actual backing edge IDs, directions and evidence. Methods can differ within an aggregate; counts do not imply one uniform confidence level.

Individual entities use spatial bands for APIs, persistence, dependencies, symbols and source structure. Positions are reproducible for the same ordered semantic input and profile. Height does not encode importance, correctness or deployment. Selected nodes present in a retrieved scope are prioritized before visual budgets. Three profiles bound node/edge rendering: Cinematic 200/400, Balanced 140/270, Compatibility 80/120. Entity queries follow the corresponding node budget.

This is semantic level switching and directory drill-down, not a claim of automatic metric-driven level of detail at every zoom distance. Unknown service boundaries and unresolved dynamic targets remain unknown.
