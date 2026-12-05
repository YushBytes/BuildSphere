# Agent Runtime API (Phase 4)

Every route requires:

- the service API key, `X-API-Key`;
- a platform user, which in `AUTH_MODE=dev_header` is the **unverified** development header `X-User-Id` ([ADR-012](../decisions/ADR-012-identity-boundary.md); not production authentication).

Project routes check organization membership: other organizations get 403, and ids from another project get 404. Bodies are limited by `MAX_REQUEST_BYTES`.

## Definitions

| Method | Path | Result |
|---|---|---|
| `GET` | `/v1/agents` | Registered agents: id, version, description, capabilities, permissions, pinned tools, snapshot requirement, limits |
| `GET` | `/v1/agents/{agent_id}?version=n` | Highest version by default, or the one given. Adds input and output JSON schemas and tool details (permissions, `requires_approval`, `mutating`, timeouts, input schema). `404 unknown_agent` |

## Executions

Base: `/v1/projects/{project_id}`

| Method | Path | Notes |
|---|---|---|
| `POST` | `/agent-executions` | Body `{"agent_id", "version"?, "input": {...}, "snapshot_version"?, "artifact_ids"?: [...] (≤ 20)}`. Returns `202` with the result object (`status: queued`), or `200` for an `Idempotency-Key` replay |
| `GET` | `/agent-executions?limit&offset` | Newest first |
| `GET` | `/agent-executions/{execution_id}` | Structured result (below) |
| `GET` | `/agent-executions/{execution_id}/actions` | Ordered history: step, kind, tool, status, sanitized input and result, error code, attempt, duration |
| `GET` | `/agent-executions/{execution_id}/approvals` | Approval requests, with the exact input being authorized and its `operation_sha256` |
| `GET` | `/agent-approvals?status&limit` | Phase 11. Read-only list of the project's agent tool approvals (`status`: `pending`, `approved`, `rejected`, `expired`; `limit` ≤ 200), each with `execution_id` and `agent_id`. Member |
| `POST` | `/agent-approvals/{approval_id}/decision` | **Owner/admin.** Body `{"decision": "approved"\|"rejected", "operation_sha256": "<64 hex>", "note"?}` |

`POST /agent-executions` errors:

| Status and code | Cause |
|---|---|
| `404 unknown_agent` | No such agent or version |
| `422 invalid_agent_input` | Input doesn't match the schema; response includes `fields` |
| `422 snapshot_required` / `snapshot_not_accepted` | Snapshot given or missing against the agent's rule |
| `409 not_approved` / `not_ready` / `stale_snapshot` / `snapshot_not_found` / … | Snapshot rejected by `accept_snapshot` |
| `404 artifact_not_found` | A granted artifact is not in this project |
| `409 idempotency_conflict` | Same key, different request |

Decision errors:

| Status and code | Cause |
|---|---|
| `409 operation_mismatch` | Echoed hash doesn't match the operation awaiting approval |
| `409 approval_not_pending` | Already decided |
| `409 approval_expired` | Expired; the operation will not run |
| `409 execution_not_waiting` | Execution cancelled or finished |
| `403` | Caller is a member, not owner/admin |

**Result object:**

```json
{
  "execution_id": "…", "run_id": "…", "agent_id": "engineering_planner", "agent_version": 1,
  "status": "queued | running | awaiting_approval | succeeded | failed | cancelled",
  "output": {"…": "validated against the agent's output schema"},
  "completion_reason": "final_answer", "error_code": null, "error_message": null,
  "steps_used": 3,
  "actions": [{"seq": 1, "step": 1, "kind": "tool_call", "tool": "plan.get_engineering_plan@1",
               "status": "executed", "input_sha256": "…", "error_code": null, "duration_ms": 12}],
  "artifact_ids": ["<agent_result artifact>", "<approved proposal artifact>"],
  "usage": {"requests": 3, "tokens": 9120, "cost_micros": 0, "failed_requests": 0},
  "snapshot_version": 2, "started_at": "…", "completed_at": "…", "created_at": "…"
}
```

Action statuses:

| Status | Meaning |
|---|---|
| `executed` | The tool ran |
| `failed` | The tool returned an error |
| `denied` | Policy refused the call, or the approval did not match |
| `awaiting_approval` | Waiting for a person |
| `rejected` | Rejected or expired, so not run |
| `accepted` | A final answer that passed validation |
| `invalid` | A response or final output the runtime refused and fed back |

The result never contains raw provider output or reasoning text. Lifecycle and progress events stream from `GET /v1/projects/{id}/runs/{run_id}/events`:

- `AGENT_STARTED`, `AGENT_STEP`;
- `AGENT_TOOL_AUTHORIZED`, `AGENT_TOOL_DENIED`, `AGENT_TOOL_EXECUTED`, `AGENT_TOOL_FAILED`, `AGENT_TOOL_REJECTED`;
- `AGENT_APPROVAL_REQUESTED`, `AGENT_APPROVAL_DECIDED`;
- `TASK_SUSPENDED`, `TASK_RESUMED`;
- `AGENT_COMPLETED`, `AGENT_FAILED` (with duration and code).

## Example: planner with an approved proposal

```bash
P=http://localhost:8000/v1/projects/$PROJECT_ID; H=(-H "X-API-Key: $API_KEY" -H "X-User-Id: $USER_ID")
curl -X POST $P/agent-executions "${H[@]}" -H 'Content-Type: application/json' \
     -d '{"agent_id": "engineering_planner", "snapshot_version": 2}'
curl $P/agent-executions/$EXEC "${H[@]}"                  # status: awaiting_approval
curl $P/agent-executions/$EXEC/approvals "${H[@]}"        # review the exact input + operation_sha256
curl -X POST $P/agent-approvals/$APPROVAL/decision "${H[@]}" -H 'Content-Type: application/json' \
     -d '{"decision": "approved", "operation_sha256": "<hash from the approval>"}'
curl $P/agent-executions/$EXEC "${H[@]}"                  # status: succeeded, output.applied == false
```

Generation needs an organization budget under `LLM_BUDGET_POLICY=enforce`, which production always uses (see [`workflows-api.md`](workflows-api.md#usage-and-budgets-adr-008)).
