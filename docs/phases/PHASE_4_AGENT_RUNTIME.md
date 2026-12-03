# Phase 4: Agent Runtime (completed)

**Goal:** controlled, auditable, provider-neutral execution of task-scoped AI agents, integrated with Boom rather than replacing it.

Decision: [ADR-013](../decisions/ADR-013-agent-runtime.md). Design: [`agent-runtime.md`](../architecture/agent-runtime.md). Security: [`AGENT_RUNTIME_SECURITY.md`](../security/AGENT_RUNTIME_SECURITY.md). API: [`agent-runtime-api.md`](../api/agent-runtime-api.md).

## Starting point (verified)

`main` at `96a9e4a` (Phase 3), CI green. I inspected and reused:

- Boom task engine and registry;
- `MeteredLLMClient` and `LedgerMeter`;
- artifact registry;
- `accept_snapshot`;
- identity boundary;
- workflow composition layer.

## Commits

| Commit | Scope |
|---|---|
| `fe26fc4` | Boom: suspend worker tasks for human decisions (`TaskSuspended`, `suspend`, `release_suspended`, `holds_lease`, under-lock recheck) |
| `66dcafd` | Agent Runtime: registries, context, policy, engine, approvals, fenced store, built-in agents and tools, Boom handler, API, fake provider, migration, compose integration test |
| `012d504` | Security review fix: refuse approval decisions for executions no longer waiting |
| (this doc) | Documentation |

## Delivered

| Requirement | Implementation |
|---|---|
| A. Agent registry | `AgentRegistry`: validated definitions, explicit versions (pin or highest), duplicate protection, discovery API |
| B. Execution engine | `AgentRuntime`: bounded loop; schema-validated steps and outputs; evidence checks; tool execution with timeouts; results; artifacts |
| C. Execution context | Immutable `AgentContext`: trusted ids, read-only input, snapshot ref, granted artifacts, narrowed permissions, deadline, stop signal, correlation id. No secrets or DB |
| D. Provider integration | Phase 3 `MeteredLLMClient` scoped to run/task/attempt; one attempt per call (Boom retries); agent token budget as reservation cap; normalized error codes; deterministic `FakeProvider` for tests and compose (refused in production) |
| E. Tool registry | `ToolRegistry`: id, version, description, input/output schemas, permissions, approval, timeout, mutating, external effects (refused) |
| F. Permissions | `Permission` catalogue; unavailable permissions refused at registration; centralized `authorize_tool`; per-task narrowing |
| G. Approval integration | Boom `waiting_approval` reused via task suspension; `agent_approvals` bound to the operation hash; owner/admin decisions with echoed hash; rejection, expiry, mismatch and post-cancellation handling; audit and events |
| H. Memory and context | Task/run-scoped only (the execution's action history). Persistent project knowledge **deferred** |
| I. Results | `AgentResult`: identity, status, validated output, actions, artifacts, usage, completion reason, safe error, timestamps. No raw provider output or reasoning |
| J. Boom integration | `agent_execution@1` / `agent.execute@1`: durable, idempotent resume, fencing, cancellation, deadline, budget and artifact propagation, approval suspension and resumption, structured task results, ordered events |
| Built-in agents | `requirements_analyst@1`, `architecture_analyst@1`, `engineering_planner@1` on one runtime |
| Persistence | Migration `e6f7a8b9c0d1` (additive): `agent_executions`, `agent_actions`, `agent_approvals` |

## Acceptance checklist

| Criterion | Status | Evidence |
|---|---|---|
| Agent registry works; versions validated | PASS | `tests/agents/test_registry_and_policy.py` |
| Execution context is task-scoped | PASS | `test_context_is_task_scoped_read_only_and_secret_free` |
| Execution engine is bounded | PASS | max-steps, agent-timeout, invalid-response, tool-timeout tests |
| Tool registry works; permissions enforced | PASS | policy and tool-outcome tests |
| Approval enforcement works | PASS | approval tests (in-process and HTTP), incl. modified input, expiry, unauthorized approver, restart |
| Provider integration reuses metering; budgets cannot be bypassed | PASS | ledger assertions; budget, fail-closed and token-cap tests; `test_no_bypass.py` |
| Agent execution runs through Boom | PASS | every runtime test runs through Boom workers |
| Results structured and validated; artifacts registered | PASS | result and artifact assertions; evidence checks |
| Multi-tenant boundaries tested | PASS | `test_cross_tenant_access_is_denied` |
| Three built-in agents use the same runtime | PASS | built-in agent tests; `test_all_builtin_agents_share_one_runtime` |
| Worker recovery and cancellation tested | PASS | crash resume, stale-worker fencing, cancellation, concurrency tests |
| Fake-provider Docker Compose integration passes | PASS (local) / CI at delivery | `scripts/compose_agent_smoke.py` against `docker-compose.agent-smoke.yml`; also in the CI `docker` job |
| PostgreSQL migrations verified | PASS | upgrade → check → downgrade base → upgrade, PostgreSQL 16 and SQLite |
| Security tests pass | PASS | `AGENT_RUNTIME_SECURITY.md` requirement table |
| Documentation complete | PASS | linked documents |
| CI passes on the final pushed commit | Recorded at delivery | see final report |
| Persistent project memory | DEFERRED | No safe, demonstrated need yet (ADR-013) |
| Approval expiry sweeper | DEFERRED | Expiry enforced at decision and resume time |
| Sandbox / file modification / command execution | DEFERRED (by design) | Unavailable permissions; ADR-011 |

## Test evidence (local, before push)

| Check | Result |
|---|---|
| Suite, SQLite | **505 passed, 2 skipped** (PostgreSQL-only integration tests) |
| Suite, PostgreSQL 16 | **510 passed** |
| Agent Runtime tests | 79 (`tests/agents`), plus 4 new Boom suspension tests |
| Compose integration (real image, PostgreSQL, API and worker processes, fake provider) | PASS: fail-closed without a budget, end-to-end execution, ledger, artifact hash, ordered events |
| Alembic | round trip with no drift, PostgreSQL 16 and SQLite |
| ruff baseline / strict / format; mypy | pass; no issues in 71 source files |
| Live LLM calls | none |
| `tests/test_parser.py` | not run |

Phase 5 (Project Intelligence) has **not** been started.
