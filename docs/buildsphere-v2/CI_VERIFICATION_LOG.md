# CI verification log

| SHA | Exact run | Last observation |
| --- | --- | --- |
| 964b06d7b4b9951a39860a131b4033da5a144f2b | [48029919757](https://github.com/YushBytes/BuildSphere/actions/runs/48029919757) | Seven jobs started. |
| ca5dbe0f957dddd52f8469bc16d4f2855e3872fd | [48031340140](https://github.com/YushBytes/BuildSphere/actions/runs/48031340140) | Sandbox runtime result missing. Retry later cancelled by a newer push. |
| 553fa32a463b9349179a9627d71f0817ecba2ae2 | [48101644487](https://github.com/YushBytes/BuildSphere/actions/runs/48101644487) | Failed two architectural guards. Corrected by moving the API to workflows and using the designated provider boundary. |
| f189d1d78f2b949c1172bed33ab81b49716ae7c3 | [48105447671](https://github.com/YushBytes/BuildSphere/actions/runs/48105447671) | Six jobs passed. Remaining job cancelled by the next push. |
| 2f1de693a0f1b6c3273a0d14ab0f569b86a01ba1 | [48108648847](https://github.com/YushBytes/BuildSphere/actions/runs/48108648847) | CI VERIFIED. All seven jobs passed on this exact SHA. |

0b3a901a647bff3b968db6ffd8624b1d3a728df3: run 48118184941 completed with six jobs passing and the Python job failing four new Copilot tests on an unconfigured process-global registry. An explicit per-test registry fixture addresses the isolation issue. Ordered local regression passed 17 tests. Full CI verification remains required on the fix commit.

386de654bb2f51d17f947fdd9ec5ea2dd2ee32ce: run 48232389116 passed the complete Python suite, frontend, operations, Docker integration and cross-system security. The real-runtime job passed on its unchanged same-SHA retry. Lint failed only the formatter on tests/boom/test_engine_api.py; corrected locally. Overall status remains failure until that fix is pushed and all jobs pass on its exact SHA.

34e60f3a919b1f2a41ff71abb32ff325595cf2e9: CI VERIFIED. All seven jobs succeeded on exact-SHA run 48236304401, including full Python, frontend, security/integration and real gVisor runtime checks.

## 1e278359fd7ebed330392fb56ab54375aa2b167f

Run 48241790766: six jobs passed, including frontend, cross-system security, operations, Docker and real gVisor runtime. The full Python job passed PostgreSQL and its migration round trip, then hit the 20-minute job timeout during SQLite. Job API 148090366668 records cancellation at 06:31:55 UTC on December 9, 2026. This commit is not an all-green result. The next milestone raises only this job allowance to 40 minutes so both unchanged complete suites can finish; all seven jobs and security checks are preserved.

## c8bb52731ca597cabef07064ead9f4a9768dc41e

Run https://github.com/YushBytes/BuildSphere/actions/runs/48278612615 passed all seven jobs on this exact pushed SHA, including complete PostgreSQL and SQLite suites, migration drift/round trips, frontend/browser checks, cross-system security, real gVisor runtime, Docker/live-browser integration and operations. The 40-minute allowance preserved both complete suites and resolved the previous timeout without reducing tests.

A separate local run passed 1,042 tests with 25 documented environment/opt-in skips in 858.33 seconds; the protected parser and separately managed cross-system integration directory were excluded explicitly. Final frontend tour/timeline/layout refinements form a subsequent commit and require their own exact-head CI. The final handoff and PR description link the authoritative run for that commit; this log records only already observed SHAs.

## a55b95425abad5ba28c35da5c1bafac6ef13efaf

Push run https://github.com/YushBytes/BuildSphere/actions/runs/48283640062 passed all seven jobs. PR #3 was created draft and unmerged. Its initial PR run 48286178363 is a checkpoint for this SHA; a subsequent graph-coverage correction supersedes this application head. The current PR head and its own push/PR runs are the final acceptance gate.
