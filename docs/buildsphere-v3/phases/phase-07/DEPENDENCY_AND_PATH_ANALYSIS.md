# Dependencies, cycles and paths

Traversal is breadth-first over bounded SQL frontiers of 200 IDs. Incoming traversal follows target-to-source while preserving each stored edge's original source and target. Outgoing traversal follows source-to-target. Both directions are explicit. Node IDs are namespaced by analysis in all storage queries.

The X-Ray neighborhood defaults to semantic edge kinds, depth one and 200 nodes. The interface offers depth one through four; the backend caps X-Ray depth at the smaller of six and the configured traversal limit. Existing graph traversal/path APIs preserve the configured maximum. The shared traversal also caps edges at 10,000 and checks a cooperative two-second deadline before each SQL batch. This is not a database statement timeout or a guarantee that one slow query completes within two seconds. Reached limits are returned explicitly.

Path reconstruction uses breadth-first predecessors from the bounded returned graph. A found path is shortest within that returned directed graph and selected depth. Missing paths distinguish `no_path_within_depth` from `limit_reached`; neither means no path exists anywhere in the repository. A source equal to target is a valid zero-edge path and is never treated as a cycle witness.

Directed DFS produces at most ten back-edge cycle witnesses over the returned neighborhood. Every witness contains actual stored edges with a closed node sequence. Witnesses are not exhaustive cycle enumeration and do not prove the rest of the repository acyclic. The same bounded engine powers incoming impact candidates; there is no competing impact graph.

See [query architecture](GRAPH_QUERY_ARCHITECTURE.md) for measurements and [evaluation](GRAPH_AND_AI_EVALUATION.md) for controlled expected outcomes.
