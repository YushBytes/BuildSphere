# Assembly Sandbox API (Phase 6)

**Base path:** `/v1/projects/{project_id}/sandbox`

**Every request needs:**
- `X-API-Key`;
- `X-User-Id`, the development identity stub (ADR-012). It is not authentication.

**Access:**
- the caller must be a member of the project's organization, otherwise `403`;
- ids that belong to another project return `404`;
- routes marked **admin** require the owner or admin role.

**Errors** are JSON: `{"code": "...", "detail": "..."}`.

## Workspaces

| Method | Path | Notes |
|---|---|---|
| POST | `/workspaces` | Body `{"snapshot_id"}`. Copies a ready snapshot of this project. `201` returns the workspace. `404` if the snapshot is not in this project |
| GET | `/workspaces?limit&offset` | Lists workspaces, newest first |
| GET | `/workspaces/{id}` | Returns `revision`, `revision_sha256`, `status`, counts and `expires_at` |
| GET | `/workspaces/{id}/files?path_prefix&limit&offset` | Lists `path`, `sha256`, `size_bytes`, `origin` and `revision` for each file |
| POST | `/workspaces/{id}/cleanup` | **admin**. Deletes the file rows and marks the workspace `cleaned`. `409 workspace_in_use` if executions are unfinished |

## Executions

### `POST /executions` returns `202`

An optional `Idempotency-Key` header makes retries safe: a repeated key returns `200` with the same job, and a different body with the same key returns `409`.

```json
{
  "workspace_id": "...",
  "workspace_revision": "<64 hex: must equal the workspace's current revision_sha256>",
  "image": "python-3.12",
  "command": ["python", "-m", "pytest", "-q"],
  "purpose": "test",
  "outputs": [{"path": "reports", "name": "test-reports", "media_type": "application/xml", "max_bytes": 1048576}],
  "working_dir": null,
  "environment": {"CI": "1"},
  "limits": {"wall_clock_seconds": 300, "memory_mib": 512},
  "network": "none"
}
```

| Field | Rules |
|---|---|
| `purpose` | One of `build`, `test`, `lint`, `typecheck`, `install`, `run`, `preview`, `custom` |
| `limits` keys | `wall_clock_seconds`, `cpu_millicores`, `memory_mib`, `max_processes`, `disk_mib`, `max_output_bytes`. Defaults and bounds are in the [architecture doc](../architecture/assembly-sandbox.md#limits) |
| `outputs[].path` | Relative to `/workspace/out` inside the sandbox |

**Response.** The job (see below). Its `requires_approval` and `approval_reasons` fields can contain `initial_execution`, `shell_command`, `dependency_installation` and `command_outside_templates`.

**Errors:**
- `422`: `image_not_allowed`, `network_policy_unsupported`, `env_not_allowed`, `invalid_command`, `invalid_limits`, `invalid_execution_request`;
- `409`: `workspace_revision_mismatch`, `workspace_not_active`, `idempotency_conflict`;
- `404`: workspace not found;
- `503 sandbox_unavailable`: no isolated runtime is configured.

### Other execution routes

| Method | Path | Notes |
|---|---|---|
| GET | `/executions?workspace_id&limit&offset` | Lists jobs |
| GET | `/executions/{id}` | Returns the job: `status`, `spec_sha256`, `command`, `image`, `limits`, `network`, approval fields, `exit_code`, `failure_code`, `failure_message`, `duration_ms`, `resources`, artifact ids, `collection` (log byte counts, dropped paths), `cleanup_status`, Boom `tasks` |
| POST | `/executions/{id}/approval` | **admin**. Body `{"decision": "approved"\|"rejected", "spec_sha256", "note"?}`. The hash must equal the job's current hash (`409 spec_mismatch`). The job must be waiting (`409 not_waiting_for_approval`). Rejection cancels it with `failure_code: REJECTED` |
| POST | `/executions/{id}/cancel` | Cancels the Boom run. Jobs that never reached the runtime become `cancelled`. A running job becomes `cancelling` and its container is killed on the next check. `409 already_finished` if the job is already terminal |
| GET | `/executions/{id}/logs?stream=stdout\|stderr` | `text/plain`, bounded, with an `X-Log-Truncated` header. `404` until collected |
| GET | `/executions/{id}/artifacts` | Lists the logs and declared outputs, with sha256, size and provenance metadata. Download content via `/v1/projects/{project_id}/artifacts/{artifact_id}/content` (hash verified) |

### Job status values

`queued`, `preparing`, `awaiting_approval`, `running`, `collecting`, `completed`, `failed`, `cancelling`, `cancelled`, `expired`, `cleanup_failed`.

Common `failure_code` values:

| Category | Codes |
|---|---|
| Command and limits | `COMMAND_FAILED`, `DEADLINE_EXCEEDED`, `MEMORY_LIMIT_EXCEEDED`, `OUTPUT_LIMIT_EXCEEDED`, `UNSAFE_OUTPUT_*` |
| Binding and approval | `SPEC_TAMPERED`, `APPROVAL_MISMATCH`, `WORKSPACE_CHANGED`, `REJECTED`, `CANCELLED` |
| Runtime and recovery | `RUNTIME_PROFILE_UNAVAILABLE`, `RUNTIME_UNAVAILABLE`, `LOST` |

## Reconciliation

| Method | Path | Notes |
|---|---|---|
| POST | `/reconcile` | **admin**. Starts `sandbox_reconcile@1` for this project. `202 {"run_id"}`. The report is the run's step output |

## Agent tools

Tools are available to agents that hold the matching permissions:

| Tool | Permission | Approval |
|---|---|---|
| `workspace.list@1` | `workspace.read` | — |
| `workspace.read@1` (UTF-8, ≤ 32 KiB) | `workspace.read` | — |
| `sandbox.inspect@1` | `workspace.read` | — |
| `workspace.write@1` | `workspace.write` | Required (bound to the exact input) |
| `sandbox.execute@1` | `sandbox.execute` | Required. The approval covers the sandbox job, so no second approval is needed |
