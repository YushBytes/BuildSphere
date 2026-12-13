# Real-project verification

Existing public immutable snapshots were reused; no imported source or dependencies were executed or installed. Exact source/version/analysis identities and five-sample measurements are in [the benchmark](evidence/source-benchmark.json).

| Project | Inventory | Selected source | Lines |
| --- | ---: | --- | ---: |
| https://github.com/pallets/flask | 236 | `src/flask/app.py` | 1686 |
| https://github.com/expressjs/express | 216 | `test/app.router.js` | 1217 |
| https://github.com/vercel/next-learn | 311 | `dashboard/final-example/app/ui/skeletons.tsx` | 218 |
| https://github.com/fastapi/full-stack-fastapi-template | 174 | `backend/app/tests/api/routes/test_users.py` | 486 |
| controlled | 109 | `large.py` | 1202 |

Each project exercised directory, range retrieval, outline, path/symbol search and literal matching/no-match scans. Controlled revisions additionally cover 95-child pagination, changed/removed files, 300 declarations, a 6000-character line, 1202-line file, binary/oversize/empty files, Unicode paths, inert HTML and withheld credentials. Exact symbol lookup navigated to symbol_299 beyond the 200-node outline. [Boundary record](evidence/source-boundaries.json).

Public source licenses and original acquisition identities remain in [Phase 7 source notices](../phase-07/source-licenses/) and [verification provenance](../phase-07/REAL_PROJECT_VERIFICATION.md). Source excerpts are attributed to their original projects. This is representative exercised coverage, not universal verification of every symbol or language.
