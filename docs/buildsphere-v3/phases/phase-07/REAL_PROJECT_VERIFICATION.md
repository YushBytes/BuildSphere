# Real-project verification

13 December 2026 (Asia/Kolkata). Existing public-source immutable snapshots were reused. No imported repository was executed or installed.

| Repository | Stored nodes | Stored edges | Default-scope inventory files | Aggregate counts checked |
|---|---:|---:|---:|---:|
| pallets/flask | 1334 | 1823 | 41 | 3 |
| expressjs/express | 2569 | 2636 | 19 | 3 |
| vercel/next-learn | 942 | 1176 | 234 | 5 |
| fastapi/full-stack-fastapi-template | 935 | 1180 | 124 | 8 |

Each record in [the runtime verification data](verification/real-project-verification.json) contains the original repository commit/ref, source snapshot and analysis IDs, actual source candidate, hierarchy response, known directed path and query measurements. These are selected stored graphs, not invented demo data. Express is the measured 2,569-node larger-project workload; the selected Next Learn snapshot is 942 nodes and the FastAPI snapshot is 935 nodes. Earlier assumptions about their size were corrected from actual API counts.

Checks compare directory drill-down file counts with the parent inventory group, inspect aggregate backing counts, preserve edge endpoint identities/directions, exercise actual known one-hop paths and validate that bounded returned edges connect returned nodes. Real source evidence was inspected in the browser and during Qwen citation verification. Query success alone is not treated as semantic correctness.

The [controlled source revisions](verification/controlled-projects.json) contain known `read_orders → build_order → persist_order` calls, an `alpha → beta → alpha` cycle, an isolated function, unresolved dynamic registry dispatch and an unsupported Java file. Their source is retained in the fixture record and never executed. The second immutable revision adds a function. Browser checks distinguish those versions and reject a deliberately mismatched version/analysis pair with 404.

All four real projects were rendered in a native Edge browser. Architecture, source hierarchy, source inspection, dependency/API/persistence filters, paths, impact and fallback are covered collectively in [the A–L walkthrough record](verification/browser-journeys.json), with deterministic algorithm tests providing exact controlled outcomes. This is representative verification, not a claim that every edge in every repository was manually reviewed.

[Checked controlled outcomes](verification/controlled-outcomes.json) confirm that Unsupported.java is represented only as a file, and dynamic registry dispatch has no invented resolved outgoing CALLS target.
