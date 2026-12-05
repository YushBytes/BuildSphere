# Workflows, runs, usage and artifacts API (Phase 3)

Every route requires:

- the service API key, `X-API-Key`;
- a platform user identity, which in `AUTH_MODE=dev_header` is the **unverified** development header `X-User-Id` ([ADR-012](../decisions/ADR-012-identity-boundary.md)).

Users from other organizations get `403`. An id from another project gets `404`. Request bodies are limited to `MAX_REQUEST_BYTES` (`413`).

## Engineering Brief (asynchronous)

Base: `/v1/projects/{project_id}/intelligence`

| Method | Path | Who | Result |
|---|---|---|---|
| `POST` | `/brief-runs` | project members | `202` new run, or `200` for an `Idempotency-Key` replay; `409 precondition_failed` with no idea; `409 idempotency_conflict` |
| `GET` | `/brief-runs/{run_id}` | members | run, tasks, `snapshot` (version, `content_sha256`, `ready_for_planning`, `validation_status`) and `approval` (`pending`, `not_ready`, `waiting`, `approved` or `rejected`) |
| `POST` | `/brief-runs/{run_id}/approval` | org owner/admin | body `{"decision": "approved"\|"rejected", "content_sha256": "<64 hex>", "note"?}`. Returns `200` with the updated run. Errors: `409 hash_mismatch`, `not_ready`, `stale_snapshot`, `not_waiting_for_approval`; `403` for members |
| `POST` | `/{kind}/generate`, `/clarifications/generate` | — | `410 endpoint_retired` (replacement: `brief-runs`) |

A typical flow:

1. `PUT /idea`
2. `POST /brief-runs`, then poll `GET /brief-runs/{id}` or stream `GET /v1/projects/{id}/runs/{run}/events`.
3. If `approval` is `not_ready`: answer or dismiss clarifications (`/clarifications/...`), then start another brief run. Only stale steps regenerate.
4. When `approval` is `waiting`: review `GET /specification` or `GET /artifacts/specification`, then `POST /brief-runs/{id}/approval` echoing `snapshot.content_sha256`.

## Planning

| Method | Path | Body | Result |
|---|---|---|---|
| `POST` | `/v1/projects/{id}/planning-runs` | `{"snapshot_version": n}` | `202` run bound to the snapshot's id, version and hash; `200` for an idempotent replay; `409 <intake code>` (`not_approved`, `stale_snapshot`, `hash_mismatch`, `snapshot_not_found`, …) |

The plan task re-validates the snapshot when it runs and stores `engineering-plan.json` in the artifact registry (`artifact_type: engineering_plan`).

## Runs (any workflow)

Base: `/v1/projects/{project_id}/runs`

| Method | Path | Notes |
|---|---|---|
| `GET` | `` | Paginated (`limit` ≤ 200, `offset`), optional `status` filter |
| `GET` | `/{run_id}` | Run with task summaries |
| `GET` | `/{run_id}/tasks/{task_id}` | Task detail: input, result, dependencies, attempts |
| `POST` | `/{run_id}/cancel` | Durable, cooperative cancellation. `409` if already terminal. `409 {"code": "managed_by_domain", "managed_by": "<system>"}` for runs owned by Sandbox, Quality, Recovery or Delivery: cancel those through their own endpoints (Phase 11) |
| `POST` | `/{run_id}/resume` | Re-runs failed, cancelled and upstream-skipped tasks. `409` unless failed or cancelled; `409 managed_by_domain` for owned runs |

Every run carries `managed_by`: the owning system (`sandbox`, `quality`, `recovery`, `delivery`) or `null` for generic runs (briefs, plans, repository analysis, agents).
| `GET` | `/{run_id}/events` | Server-Sent Events, ordered by gapless `id` (sequence). Resume with `Last-Event-ID` or `?after=`. The stream ends with `STREAM_END` after 15 s or when the run is terminal |

## Usage and budgets ([ADR-008](../decisions/ADR-008-llm-usage-ledger.md))

| Method | Path | Who | Notes |
|---|---|---|---|
| `PUT` | `/platform/organizations/{org_id}/budgets` | org owner/admin | Upsert by `(scope_type, scope_id, period)`. `scope_type` is `organization` (omit `scope_id`), `project`, `run` or `task` (that resource's id, which must belong to the org) or `member` (user id). `period` is `hour`, `day`, `month` or `total`. Optional `limit_requests`, `limit_tokens`, `limit_cost_micros` (≥ 0, null = no limit), `enabled`. Audited |
| `GET` | `/platform/organizations/{org_id}/budgets` | members | — |
| `GET` | `/v1/projects/{id}/usage` | members | Summary per period (requests, tokens, cost), count of entries with unknown cost, and a paginated ledger. No prompts or responses |

Under `LLM_BUDGET_POLICY=enforce`, which is required in production, generation is refused until an enabled organization budget exists.

## Artifacts

Base: `/v1/projects/{project_id}/artifacts`

| Method | Path | Notes |
|---|---|---|
| `GET` | `` | Filters `run_id` and `artifact_type`; paginated |
| `GET` | `/{artifact_id}` | Metadata: type, name, version, media type, size, `sha256`, metadata. Storage paths are never exposed |
| `GET` | `/{artifact_id}/content` | Re-hashed on every read and served as an attachment with `X-Content-SHA256`, `ETag` and `nosniff`. `409 artifact_integrity_failed` if the stored content no longer matches |
