# Phase 5 real-project verification

Real anonymous GitHub acquisition and final `pi-2.2` analysis. No third-party project was installed or executed. Snapshots, source blobs and full third-party source remain outside the repository; published evidence contains bounded facts and checked declarations. The isolated review database is separate from the owner database.

| Public source / revision | Files inventoried / parsed | Symbols | Graph nodes / edges | Withheld/skipped |
|---|---:|---:|---:|---|
| [flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) · main · `49943b5a94413a530761350f04e896f76e8d620e` | 236 / 105 | 919 | 1334 / 1823 | binary: 5, secret_excluded: 1 |
| [express](https://github.com/expressjs/express/tree/43fca52d28a422c8be48fd489cbd4f2d6152bab6) · master · `43fca52d28a422c8be48fd489cbd4f2d6152bab6` | 216 / 150 | 2027 | 2601 / 2668 | secret_excluded: 1 |
| [next-learn](https://github.com/vercel/next-learn/tree/bb2558441a6673ab76c89914c25018bffa27a2ba) · main · `bb2558441a6673ab76c89914c25018bffa27a2ba` | 311 / 131 | 467 | 942 / 1176 | binary: 41, secret_excluded: 7 |
| [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template/tree/af086764b3615706f278f79273e86df682338108) · 0.7.0 · `af086764b3615706f278f79273e86df682338108` | 174 / 97 | 596 | 935 / 1180 | binary: 9, excluded_directory: 4, secret_excluded: 2 |

## Correctness observations

### https://github.com/pallets/flask

Framework/library evidence reported: Celery, Flask, Redis client, pytest.
Parser coverage: full: 83, heuristic: 2, inventory_only: 1, structured_partial: 20.

- Verified [has_app_context at src/flask/ctx.py:235](https://github.com/pallets/flask/blob/49943b5a94413a530761350f04e896f76e8d620e/src/flask/ctx.py#L235) against the hash-verified immutable source excerpt.
- Checked the import at `src/flask/sansio/app.py:32` and its included target `src/flask/sansio/scaffold.py`; the persisted IMPORTS edge corresponds to the real declaration.
- Checked declared `GET /tasks/result/<id>` at `examples/celery/src/task_app/views.py:11`. This is source evidence, not a deployed endpoint test.

### https://github.com/expressjs/express

Framework/library evidence reported: Redis client.
Parser coverage: structured: 142, structured_partial: 8.

- Verified [createApplication at lib/express.js:36](https://github.com/expressjs/express/blob/43fca52d28a422c8be48fd489cbd4f2d6152bab6/lib/express.js#L36) against the hash-verified immutable source excerpt.
- Checked the import at `test/res.redirect.js:5` and its included target `test/support/utils.js`; the persisted IMPORTS edge corresponds to the real declaration.
- Checked declared `GET /` at `examples/auth/index.js:84`. This is source evidence, not a deployed endpoint test.

### https://github.com/vercel/next-learn

Framework/library evidence reported: Next.js, React, Tailwind CSS.
Parser coverage: structured: 125, structured_partial: 6.

- Verified [InvoiceSkeleton at dashboard/final-example/app/ui/skeletons.tsx:47](https://github.com/vercel/next-learn/blob/bb2558441a6673ab76c89914c25018bffa27a2ba/dashboard/final-example/app/ui/skeletons.tsx#L47) against the hash-verified immutable source excerpt.
- Checked the import at `dashboard/final-example/app/ui/customers/table.tsx:3` and its included target `dashboard/final-example/app/ui/search.tsx`; the persisted IMPORTS edge corresponds to the real declaration.

### https://github.com/fastapi/full-stack-fastapi-template

Framework/library evidence reported: Alembic, FastAPI, HTTPX, Pydantic, React, SQLAlchemy, Starlette, Vite, pytest.
Parser coverage: full: 41, inventory_only: 10, structured: 55, structured_partial: 1.

- Verified [authenticate at backend/app/crud.py:40](https://github.com/fastapi/full-stack-fastapi-template/blob/af086764b3615706f278f79273e86df682338108/backend/app/crud.py#L40) against the hash-verified immutable source excerpt.
- Checked the import at `frontend/src/client/core/ApiError.ts:1` and its included target `frontend/src/client/core/ApiRequestOptions.ts`; the persisted IMPORTS edge corresponds to the real declaration.
- Checked declared `GET /` at `backend/app/api/routes/items.py:14`. This is source evidence, not a deployed endpoint test.

Express is the framework implementation itself: the dependency/import detector did not invent an Express dependency from the repository name. Its declared Redis client was reported; Express-style routes retain their actual confidence. CommonJS exports/dynamic dispatch explain the conservative call coverage.

Next-learn includes several learning packages and real TS/TSX/JSX source. Six files disclosed parser diagnostics; a checked JSX example showed the installed grammar rejects some raw query-parameter ampersands. These diagnostics are coverage limits, not a claim that Next.js cannot build. File-based Next API routing is not universally extracted.

The current full-stack template revision was separately attempted and safely rejected with `UNSAFE_ENTRY` because its archive contains a link/special entry. Its explicitly selected `0.7.0` tag succeeded; the verified tag commit is shown above. No security exception was added. Cross-file FastAPI registration prefixes and SQLModel-specific semantics are not represented as complete runtime coverage.

Additional controlled sources: three explicitly selected local TS/package files; a changed six-file archive with Go inventory-only, malformed Python and withheld `.env`; a 1,500-file source for cancellation/resume and benchmarking; a 1,501-file source for queued/running/completed verification; and a supplied one-operation OpenAPI contract. These are labeled test sources, not additional public repositories.

Manual checks include symbols, included import targets, declaration routes and graph relationships. The full-stack `authenticate` function and its source-call neighborhood provide a supported call example; dynamic dispatch is deliberately incomplete. No complete runtime call graph or vulnerability audit is claimed.

Licensing/attribution: [Flask BSD-3-Clause](https://github.com/pallets/flask/blob/main/LICENSE.txt), [Express MIT](https://github.com/expressjs/express/blob/master/LICENSE), [Next Learn repository](https://github.com/vercel/next-learn), [full-stack template MIT](https://github.com/fastapi/full-stack-fastapi-template/blob/master/LICENSE). Public source was inspected as data; no third-party asset or full checkout is redistributed in these docs.

Machine-readable corroboration: [real-project evidence](evidence/real-project-verification.json).
