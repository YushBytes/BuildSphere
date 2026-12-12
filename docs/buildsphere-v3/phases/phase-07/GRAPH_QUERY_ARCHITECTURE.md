# Graph query architecture

The Phase 7 implementation replaces per-node traversal SQL with indexed frontier batches of at most 200 identities. It preserves original graph IDs, edge direction and provenance. Root validation, frontier expansion and final node retrieval remain analysis-scoped. Incoming exploration follows reverse reachability without reversing stored edge metadata.

## Algorithms and limits

- Breadth-first traversal: node/depth budgets, at most 10,000 stored edges, cooperative two-second checks before each SQL batch. A slow individual SQL statement is not interrupted by that check.
- Directed bounded path: breadth-first predecessors over the returned scope; found, no_path_within_depth and limit_reached outcomes are distinct. No runtime execution-path claim is made.
- Cycles: iterative directed DFS, at most ten actual back-edge witnesses in the returned graph, not exhaustive enumeration.
- Hierarchy: SQL inventory grouping by source prefix; bounded group and aggregate responses, inspectable actual backing edges, matching category/example filters.
- Entity retrieval: database-side prefix/category/kind/search filters before pagination; edges are limited to endpoints in the current page. Pathless external dependency nodes require scoped manifest DEPENDS_ON evidence.

All new projection routes first authorize the project and resolve an exact ready analysis of the immutable source version. Existing graph/path routes retain their project/analysis boundary. No new graph database, persistence model, source execution, dependency installation or AI graph-computation service is introduced.

## Observed verification

The controlled 301-node star plus reverse cycle requires no more than five traversal SQL statements while preserving complete bounded reachability. Tests also cover incoming/outgoing directions, node truncation, edge-kind filters, pagination, paths/no-path, real cycle witnesses, invalid filters and foreign scope rejection. Strict Ruff and mypy checks passed; 73 focused backend regressions passed. Full-suite/hosted outcomes are separately recorded in [the test report](TEST_REPORT.md); counts overlap and must not be summed.

Five matched synthetic benchmark workloads span 100, 500, 1,000, 2,500 and 10,000 stored nodes. At the 2,000-node retrieval cap, the reconstructed per-node reference issues 2,000 SQL statements while batched traversal issues 13. Returned node sets were compared for equality. Actual timings, methodological limits, real-project payload bytes and authorization-inclusive SQL counts appear in [performance evidence](PERFORMANCE_AND_ACCESSIBILITY.md).

## Errors found and corrected

An unknown edge-kind filter initially allowed the trivial self-path fast path; explicit validation now returns 422. Type checking caught loop-variable reuse/optional iterator typing, which was corrected without weakening types or assertions. Aggregate inspection uses the same SQL scope as summaries, preventing independently filtered counts from being presented as matching evidence.
