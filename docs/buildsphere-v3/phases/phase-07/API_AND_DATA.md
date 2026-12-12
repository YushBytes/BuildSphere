# API and data contracts

All X-Ray routes use the existing API-key dependency plus project authorization. The version-explicit base is `/v1/projects/{project}/repository/snapshots/{version}/analyses/{analysis}/xray`.

| GET suffix | Bounded contract |
|---|---|
| `/hierarchy` | Prefix, inventory categories, example inclusion, at most 100 groups and 300 aggregate rows; total/loaded coverage |
| `/entities` | Category/prefix/kind/search filters, offset pagination, 1–200 nodes, at most 400 edges within that node page |
| `/aggregate-members` | Same grouping filters plus source/target keys and kind; at most 100 actual backing edges per page |
| `/neighborhood` | Selected entity, directions, allowed kinds, configured bounded depth, 1–2,000 nodes; explicit reached limits and cycle witnesses |

Existing `/repository/analyses/{analysis}/graph/path` adds directed bounded path reconstruction with source/target/depth/kinds/max_nodes. It returns analysis and version identities. Existing detail/search/statistics/findings/source/comparison endpoints remain available.

The existing snapshot `/context` route accepts optional `analysis_id`; when supplied it must be a ready analysis of that exact snapshot/project/workspace. Understanding and X-Ray links can therefore preserve historical analysis identity without silently selecting a newer analysis.

Prefixes reject absolute paths, backslashes, NUL and parent traversal. CSV categories and kinds use allowlists. Invalid filters return 422; unavailable/foreign entities return 404 after project authorization; unauthorized project access is rejected independently. X-Ray projection responses use private/no-store.

No migration, second persistence layer or newly installed dependency is required. Aggregation is SQL-side and portable between SQLite and PostgreSQL (`instr`/`strpos` grouping expressions). Entities exclude unscoped pathless nodes; manifest-backed dependency nodes have an explicit scoped retrieval rule.
