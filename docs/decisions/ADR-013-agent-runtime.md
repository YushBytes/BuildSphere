# ADR-013: Agent Runtime as bounded executions inside Boom tasks

- **Status:** Accepted (2026-12-03)
- **Context:** Phase 4 needs controlled, auditable, provider-neutral agents. Phase 3 already provides durable orchestration (Boom), metered LLM access (ADR-008), hashed approvals (ADR-009), an artifact registry and an identity boundary (ADR-012). The risk is building a second orchestrator, a second approval system or an unmetered path.

## Decision

- **An agent execution is one Boom task.**
  - Workflow `agent_execution@1` has one worker task, `agent.execute@1`.
  - Boom keeps scheduling, leases, fencing, bounded retries with backoff, deadlines, cancellation and ordered events.
  - The runtime (`src/agents`) owns the model loop, tool policy, context and results.
  - No new queue or worker, and no multi-agent framework.
- **Definitions are code.**
  - `AgentDefinition` and `ToolDefinition` are validated at registration.
  - Agents pin exact tool versions; a caller pins an agent version or gets the highest one.
  - Nothing is resolved from client-supplied module or function names.
- **Permissions are enforced in code by one function** (`policy.authorize_tool`). The checks run in order:
  1. the tool exists;
  2. the agent declares it;
  3. the input matches its schema;
  4. the task-scoped context grants its permissions;
  5. approval.
  - Commands, network, credentials and project-file modification are declared so they can be named and refused. Nothing grants them in Phase 4.
  - Mutating tools must require approval, and tools with external side effects are refused.
- **Context is task-scoped and immutable.** It carries trusted ids, a read-only input, the bound snapshot reference, granted artifact ids, narrowed permissions, the deadline and a stop signal. It holds no settings, environment, credentials or database session. Tools are trusted code that receive their own sessions and scope every query by the context.
- **Model protocol.**
  - Each step returns `{"action": "tool_call", "tool", "input"}` or `{"action": "final", "output"}`.
  - There is no reasoning field, so chain-of-thought is never requested, stored or shown.
  - Invalid responses and outputs are fed back and bounded (two in a row fails).
  - The final output must validate against the agent's output model and pass its evidence check (for example, references must appear in tool results).
- **Metering.**
  - The handler builds a `MeteredLLMClient` scoped to `(organization, project, user, run, task, attempt)`, with one provider attempt per call.
  - Retries belong to Boom, so they are never nested and always metered.
  - The agent's `max_total_tokens` tightens the per-task cap at reservation time.
- **Durability and idempotency.**
  - Every model decision and tool call is persisted in `agent_actions` before the loop continues.
  - A new attempt (retry, crash recovery or resumption) rebuilds the history and continues, so completed steps and tool calls are not repeated.
  - Writes run under the Boom run lock and verify the fencing token in the same transaction, so a stale worker cannot commit anything.
- **Approvals.**
  - A tool that requires approval creates an `agent_approvals` row bound to `sha256({execution, seq, tool@version, input})`.
  - The task then raises `TaskSuspended`. Boom parks it in the existing `waiting_approval` state, which releases the lease, so no worker is held.
  - An owner or admin decides by echoing the hash, and Boom's `release_suspended()` makes the task claimable again.
  - On resume, only an approved request whose hash still matches the recorded operation runs. Rejected, expired and mismatched requests are reported to the model and never run.
  - A race-free under-lock recheck covers a decision that lands before the suspension commits.
  - Specification approvals (ADR-009) are a different object (a document version, not an operation), so this is not a parallel system for the same thing.
- **Results.**
  - `agent_executions` holds the validated output, completion reason, safe error code, step count and the result artifact (`agent_result`, in the artifact registry).
  - Usage comes from the ledger by task.
  - Lifecycle status comes from Boom whenever the execution is not terminal.
- **Memory.** Context is task- and run-scoped only (the execution's own action history). Persistent project knowledge is deferred: there is no vector store and no cross-execution memory.
- **Testing provider.** `LLM_PROVIDER=fake` is a deterministic, offline scripted provider for development, tests and the compose integration test. Configuration refuses it in production, and it is still metered.

## Consequences

- Agents inherit every Boom guarantee and every ledger control without duplicating them.
- Tools must be idempotent, or keyed by task and content, because delivery is at-least-once. A tool that times out may still finish in its abandoned thread. Read-only tools are unaffected, and the only mutating built-in tool is keyed by content.
- Adding an agent means writing a definition and, if needed, tools. Routes and the engine do not change.
