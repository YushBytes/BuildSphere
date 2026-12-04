# Project Intelligence API (Phase 5)

Base: `/v1/projects/{project_id}/repository`

Every route requires:

- the service API key, `X-API-Key`;
- a platform user, which in `AUTH_MODE=dev_header` is the **unverified** development header `X-User-Id` ([ADR-012](../decisions/ADR-012-identity-boundary.md)).

Users from other organizations get 403. Ids from another project get 404. All analysis runs asynchronously in Boom (`repository_analysis@1`).

## Imports

| Method | Path | Body | Result |
|---|---|---|---|
| `POST` | `/imports/github` | `{"repository_url": "https://github.com/<owner>/<repo>", "ref"?: "<branch/tag/sha>"}` | `202` import run, or `200` for an `Idempotency-Key` replay. `422 invalid_repository_url` / `invalid_ref`. Extra fields (e.g. tokens) are `422` |
| `POST` | `/imports/archive` | Raw body: `application/zip`, `application/gzip` or `application/x-tar` (≤ `PI_MAX_ARCHIVE_BYTES`) | `202` import run. `415` wrong content type, `422 unsupported_archive`, `413` too large |
| `POST` | `/imports/private` | — | `501 private_repositories_unavailable` (no credentials vault yet) |
| `GET` | `/imports?limit&offset` | — | Import runs, newest first |
| `GET` | `/imports/{run_id}` | — | Run status, tasks with error codes, `snapshot_id`, `reused_snapshot`, `analysis_id` |
| `POST` | `/imports/{run_id}/cancel` | — | Durable, cooperative cancellation (`409` if already terminal) |

Progress events stream from `GET /v1/projects/{id}/runs/{run_id}/events` (ordered, resumable). Failed runs can be resumed with `POST /v1/projects/{id}/runs/{run_id}/resume`; completed steps are reused.

Import error codes (task `error_code`):

| Area | Codes |
|---|---|
| GitHub | `REPOSITORY_NOT_FOUND`, `PRIVATE_REPOSITORY_UNSUPPORTED`, `GITHUB_RATE_LIMITED` (retried), `GITHUB_UNAVAILABLE` (retried), `REDIRECT_REFUSED`, `REQUEST_BUDGET_EXHAUSTED`, `ARCHIVE_TOO_LARGE` |
| Archives | `UNSAFE_PATH`, `UNSAFE_ENTRY`, `COMPRESSION_RATIO_EXCEEDED`, `UNCOMPRESSED_TOO_LARGE`, `TOO_MANY_ENTRIES`, `CORRUPT_ARCHIVE` |
| Snapshot limits | `TOO_MANY_FILES`, `SNAPSHOT_TOO_LARGE`, `REPOSITORY_EMPTY` |

## Snapshots and inventory

| Method | Path | Notes |
|---|---|---|
| `GET` | `/snapshots?limit&offset` | Immutable snapshots: source, URL, branch, ref, **commit SHA**, manifest hash, counts, languages, skipped files |
| `GET` | `/snapshots/{snapshot_id}` | One snapshot |
| `GET` | `/snapshots/{snapshot_id}/files?language&category&path_prefix&limit&offset` | Inventory: path, sha256 (absent if content not stored), size, language, category, lines, `content_status` (`stored`, `secret_excluded`, `binary`, `too_large`, `undecodable`) |
| `GET` | `/snapshots/{snapshot_id}/analyses` | Analysis history for the snapshot |

## Analyses, reports, findings, documentation

| Method | Path | Notes |
|---|---|---|
| `GET` | `/analyses?limit&offset`, `/analyses/{analysis_id}` | Status, completed steps (step → artifact id), statistics |
| `GET` | `/analyses/{analysis_id}/reports/{kind}` | `kind` is `inventory`, `dependencies`, `api-database`, `architecture`, `findings`, `graph-summary` or `docs-index`. The JSON is integrity-verified on read |
| `GET` | `/analyses/{analysis_id}/findings?severity&category&limit&offset` | Static indicators with evidence; secret-like values redacted |
| `GET` | `/analyses/{analysis_id}/docs` | Generated documents (name → artifact id) |
| `GET` | `/analyses/{analysis_id}/docs/{name}` | Markdown: `overview`, `technology-stack`, `structure`, `architecture`, `modules`, `api`, `database`, `dependencies`, `risks`, `onboarding` |

## Project X-Ray graph

| Method | Path | Notes |
|---|---|---|
| `GET` | `/analyses/{id}/graph?node_kinds=a,b&edge_kinds=X,Y&limit&offset` | Nodes (paged, ≤ 5000) and the edges among them |
| `GET` | `/analyses/{id}/graph/stats` | Counts by kind and the truncation report |
| `GET` | `/analyses/{id}/graph/search?q=&kinds=&limit` | Case-insensitive match on name or path |
| `GET` | `/analyses/{id}/graph/nodes/{node_id}` | Node, incident edges and neighbours |
| `GET` | `/analyses/{id}/graph/traverse?start=&depth=&direction=out\|in\|both&edge_kinds=&max_nodes=` | Breadth-first traversal with depth ≤ `PI_MAX_TRAVERSAL_DEPTH` (`422 depth_limit_exceeded`); `truncated` is set when `max_nodes` is hit |

```json
{"id": "3f2c…", "kind": "function", "name": "index", "path": "app/api/orders.py", "line_start": 9, "line_end": 10,
 "attrs": {"signature": "(user=Depends(get_current_user))", "decorators": ["router.get"], "support": "full"}}
{"id": "9a10…", "kind": "CALLS", "source": "3f2c…", "target": "71be…",
 "evidence": {"path": "app/api/orders.py", "line": 10, "method": "python_ast", "support": "resolved"}}
```

The graph has no coordinates; clients choose 2D or 3D layouts. Ids are stable for a given snapshot and analyzer version.

## Agent

```bash
POST /v1/projects/{id}/agent-executions  {"agent_id": "repository_analyst", "input": {"analysis_id": "<id>"}}
```

The agent reads the analysis through read-only tools and returns onboarding guidance and investigation priorities. Every item cites exact paths or ids from tool results, and the output is labelled `kind: "analysis"`, `verified: false`. It needs an organization budget under `LLM_BUDGET_POLICY=enforce`. See [`agent-runtime-api.md`](agent-runtime-api.md).
