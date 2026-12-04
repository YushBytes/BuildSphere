# Agent Runtime

BuildSphere agents are **bounded execution units inside Boom tasks**. Boom owns workflow scheduling, dependencies, retries, leases, task state and durable events. The Agent Runtime owns model interaction, tool calls, context assembly, policy checks and structured results. Decision: [ADR-013](../decisions/ADR-013-agent-runtime.md). Security: [`AGENT_RUNTIME_SECURITY.md`](../security/AGENT_RUNTIME_SECURITY.md). API: [`agent-runtime-api.md`](../api/agent-runtime-api.md).

## Packages

| Path | Responsibility |
|---|---|
| `src/agents/contracts.py` | `Permission`, `ToolDefinition`, `AgentDefinition`, `ModelConfig`, step protocol, `AgentResult` |
| `src/agents/registry.py` | `ToolRegistry`, `AgentRegistry`: validation, versions, discovery |
| `src/agents/context.py` | Immutable task-scoped `AgentContext`; per-task permission narrowing |
| `src/agents/policy.py` | The single tool-authorization function |
| `src/agents/engine.py` | `AgentRuntime`: the bounded loop, tool execution with timeouts, approval settlement, prompt assembly |
| `src/agents/store.py` | Fenced persistence of executions, actions and approvals; Boom events |
| `src/agents/sanitize.py` | Secret redaction and size bounds for anything stored or shown |
| `src/agents/models.py` | `agent_executions`, `agent_actions`, `agent_approvals` (migration `e6f7a8b9c0d1`) |
| `src/agents/builtin.py` | The three built-in agent definitions |
| `src/workflows/agents.py` | `agent_execution@1` workflow and the `agent.execute@1` Boom handler |
| `src/workflows/agent_tools.py` | Built-in tools: trusted platform code, scoped by context |
| `src/workflows/agents_api.py` | HTTP API |
| `src/llm/fake_provider.py` | Deterministic offline provider (`LLM_PROVIDER=fake`, never in production) |

Dependency direction, enforced by AST tests:

- Boom and Intelligence never import `src.agents` or `src.workflows`;
- `src.agents` imports Boom, `src.llm`, `src.platform` and only the Intelligence **contracts**;
- the tools that read Intelligence data live in `src/workflows`.

## Lifecycle

```
POST /agent-executions ── validate agent, version, input schema, snapshot (accept_snapshot), granted artifacts
        │
        └─ Boom create_run(agent_execution@1, deterministic input, Idempotency-Key, snapshot binding)
              │
worker claims agent.execute (lease, fencing token)
        │
        handler: load execution, build AgentContext, build MeteredLLMClient(run/task/attempt, token cap)
        │
        AgentRuntime.execute
          ├─ already succeeded? return the stored result (no calls)
          ├─ last action pending? settle it (approved+hash -> run; rejected/expired/mismatch -> tell model)
          └─ loop: stop? deadline? steps? -> model step (1 metered attempt)
                     invalid -> record + feed back | tool -> authorize -> deny / approval / run | final -> validate
        │
        ├─ final        -> result artifact + execution "succeeded" (one fenced transaction) -> task succeeded
        ├─ approval     -> TaskSuspended -> task waiting_approval (lease released)
        │                     POST /agent-approvals/{id}/decision -> release_suspended -> claimable again
        ├─ AgentError   -> execution "failed" with code (terminal) -> task failed
        ├─ LLM error    -> mapped code; retryable ones retried by Boom, resuming from persisted actions
        └─ cancelled / lease lost -> TaskCancelled (nothing more is written)
```

**Execution status** (`GET .../agent-executions/{id}`):

- `succeeded` and `failed` come from the execution record (terminal agent outcomes);
- otherwise the status is derived from the Boom task: `queued`, `running`, `awaiting_approval`, `cancelled`, or `failed` after the retries ran out.

## Step protocol

The model returns one JSON object per step: `{"action": "tool_call", "tool": "<id or id@version>", "input": {...}}` or `{"action": "final", "output": {...}}`.

The prompt contains:

- the agent reference and step number;
- the task input and the snapshot reference, as **data**;
- the permitted tools with their input schemas and approval flags;
- the final output schema;
- the bounded action history, with tool results marked untrusted.

There is no reasoning field. The runtime never asks for, stores or shows chain-of-thought.

## Limits

| Limit | Where | Failure code |
|---|---|---|
| Steps per execution (across attempts) | `AgentDefinition.max_steps` (≤ 25) | `MAX_STEPS_EXCEEDED` |
| Consecutive invalid responses | 2 | `INVALID_MODEL_OUTPUT` |
| Time per attempt | `AgentDefinition.timeout_seconds` | `AGENT_TIMEOUT` |
| Task deadline | Boom `total_timeout_seconds` (3600 s, restarted after approval waits) | `DEADLINE_EXCEEDED` |
| Tokens per execution | `AgentDefinition.max_total_tokens`, enforced at reservation | `TASK_TOKEN_CAP` |
| Budgets | Usage ledger (ADR-008) | `NO_BUDGET_CONFIGURED`, `BUDGET_EXHAUSTED`, … |
| Tool time | `ToolDefinition.timeout_seconds` (≤ 60 s) and the remaining deadline | `TOOL_TIMEOUT` (fed back) |
| Stored action input/result | 16 KiB each, sanitized | truncated with a hash |
| Approval validity | `AGENT_APPROVAL_TTL_SECONDS` (default 86,400) | `APPROVAL_EXPIRED` |

## Built-in agents and tools

| Agent | Snapshot | Tools | Output guarantees |
|---|---|---|---|
| `requirements_analyst@1` | optional (or `requirements_text`) | `specification.get_section@1`, `project.get_metadata@1` | Every referenced id appears in a tool result; `modifies_approved_brief: false` |
| `architecture_analyst@1` | required | `specification.get_section@1`, `plan.get_engineering_plan@1` | References evidenced; every recommendation has `status: proposed`; `verified_implementation: false` |
| `engineering_planner@1` | required | `specification.get_section@1`, `plan.get_engineering_plan@1`, `plan.propose_changes@1` | Must echo the deterministic `plan_sha256` it read; `applied: false`; a proposal artifact exists only if a person approved it |

| Tool | Permission | Approval | Notes |
|---|---|---|---|
| `project.get_metadata@1` | `project.metadata.read` | no | Name, description, status |
| `specification.get_section@1` | `specification.read` | no | Only the snapshot bound to the run; version **and** hash re-checked; paginated, compact |
| `plan.get_engineering_plan@1` | `artifacts.read` | no | The deterministic plan for the bound snapshot, integrity-verified |
| `artifacts.read@1` | `artifacts.read` | no | Only artifacts granted at submission, from this project, text/JSON ≤ 32 KiB |
| `plan.propose_changes@1` | `artifacts.write` | **yes** (mutating) | Writes a `plan_change_proposal` artifact (`applied: false`), keyed by task and content. Never modifies the plan |

`repository.metadata.read` is used by the Phase 5 repository tools (`repository.get_architecture@1`, `repository.list_findings@1`, `repository.search_graph@1`) and the `repository_analyst@1` agent ([Project Intelligence](project-intelligence.md#agent-integration)).

## Running tests with the fake provider

```bash
pytest -q tests/agents                       # in-process: Boom workers + scripted fake models, SQLite
BUILDSPHERE_TEST_DATABASE_URL=postgresql+psycopg2://…/disposable pytest -q tests/agents   # PostgreSQL

# Full-stack integration (real image, PostgreSQL, API + worker processes, LLM_PROVIDER=fake):
: > /tmp/empty.env
docker compose -f docker-compose.agent-smoke.yml -p bs-agent-smoke --env-file /tmp/empty.env up -d --build
python scripts/compose_agent_smoke.py --base-url http://127.0.0.1:18000
docker compose -f docker-compose.agent-smoke.yml -p bs-agent-smoke --env-file /tmp/empty.env down -v
```

The smoke stack interpolates no variables, so a local `.env` holding real keys can never leak in. CI runs it in the `docker` job.

## Deferred

- No sandbox runner: agents cannot modify project files or run commands (ADR-011).
- No persistent project memory or vector store.
- No multi-agent collaboration.
- No background sweeper for expired approvals: expiry is enforced at decision time and whenever the task resumes.
