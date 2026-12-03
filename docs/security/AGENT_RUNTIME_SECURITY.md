# Agent Runtime security

_Phase 4, 2026-12-03._ BuildSphere is **not production-ready** (see [`SECURITY_OVERVIEW.md`](SECURITY_OVERVIEW.md)). This page maps each Agent Runtime security requirement to its control and test evidence. The tests are in `tests/agents` unless noted.

| # | Requirement | Control | Evidence |
|---|---|---|---|
| 1 | No provider call bypasses metering | The handler always wraps the provider in `MeteredLLMClient`. The AST guard (`tests/usage/test_no_bypass.py`) allows raw provider access only in the factory and the metered call sites | `test_a_valid_execution_runs_through_boom_and_records_everything` (one ledger row per model step) |
| 2 | No call bypasses budget reservation | Every attempt reserves first; denial means no call; reservation errors fail closed; the agent token budget is a reservation-time cap | `test_budget_exhaustion_blocks_calls_and_metering_errors_fail_closed`, `test_the_agent_token_budget_caps_reservations`; compose test (no budget → refused) |
| 3 | No unregistered tool | `authorize_tool`: unknown tools are always denied; no dynamic imports | `test_policy_decisions`, `test_tool_outcomes_are_recorded_and_fed_back[TOOL_UNKNOWN]`, `test_no_shell_code_execution_or_dynamic_imports_in_the_runtime` |
| 4 | No tool without permission | The agent declares exact tool versions; the task context narrows permissions (e.g. no snapshot → no `specification.read`); registration refuses unavailable permissions | `test_tools_not_in_the_definition_are_refused_even_if_registered`, `test_permissions_are_checked_in_code_against_the_task_context`, `test_invalid_agent_definitions_are_refused`, `test_unsafe_tools_are_refused` |
| 5 | No sensitive action without valid approval | Mutating tools must require approval; the task suspends; only an approved, hash-matching request runs | `test_a_sensitive_tool_waits_for_approval_and_runs_only_once_approved`, `test_a_rejected_operation_never_runs` |
| 6 | Approval bound to the exact operation | `operation_sha256 = sha256({execution, seq, tool@version, input})`, echoed by the approver and re-verified at execution | `test_an_approval_does_not_authorize_a_modified_operation`; `operation_mismatch` over HTTP |
| 7 | Cross-tenant execution and artifact access denied | Project authorization on every route; ids from other projects return 404; granted artifacts must belong to the project; tools re-scope by context | `test_cross_tenant_access_is_denied` |
| 8 | No provider secrets in context | `AgentContext` holds no settings, environment, credentials or session | `test_context_is_task_scoped_read_only_and_secret_free`, `test_secrets_never_reach_prompts_actions_events_or_results` |
| 9 | Provider errors and sensitive output sanitized | Errors map to stable codes; stored inputs, results and events have secret keys and configured secret values redacted, and are bounded | `test_non_retryable_provider_failures_fail_once_without_leaking`, `[TOOL_ERROR]` case, secrets test |
| 10 | Tool outputs schema-validated | Output model validation before anything is recorded or shown to the model | `[TOOL_OUTPUT_INVALID]` case |
| 11 | Bounded by deadlines and step limits | `max_steps`, agent timeout, Boom deadline, tool timeouts, invalid-response bound | `test_max_steps_are_enforced`, `test_the_agent_timeout_is_enforced`, `[TOOL_TIMEOUT]` |
| 12 | Cancellation respected | Durable cancellation check before every step plus heartbeat signal; the metered client refuses new attempts | `test_cancellation_stops_further_model_calls`, `test_cancelling_while_awaiting_approval` |
| 13 | Stale workers cannot commit | Every store write verifies the fencing token under the run lock in the same transaction; results are registered inside it | `test_a_stale_worker_cannot_commit_agent_state` |
| 14 | Boom lifecycle used | One Boom task per execution; Boom handles retries, suspension and recovery | `test_retryable_provider_failures_are_retried_by_boom…`, `test_a_crash_mid_execution_resumes…`, `test_concurrent_workers_execute_each_agent_task_exactly_once` |
| 15–16 | No arbitrary code or shell execution | No `subprocess`, `eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle` or network client modules in `src/agents` or `src/workflows`; sandbox contract never imported | `test_no_shell_code_execution…`, `tests/boom/test_sandbox_contract.py` |
| 17 | Sandbox not misrepresented | `project.files.modify` and `commands.execute` are unavailable permissions; docs state that no runner exists | registry tests; ADR-011, ADR-013 |
| 18 | No untrusted repository code executed | There is no repository ingestion; tools read only BuildSphere's own records | — |
| 19 | No hidden chain-of-thought | The step protocol has no reasoning field; only decisions, tool inputs and results are stored | secrets test asserts no reasoning fields; `AgentStep` forbids extra fields |
| 20 | Identity limitation documented | `dev_header` is an unverified stub (ADR-012) | This page; `SECURITY_OVERVIEW.md` |

## Approval authority

- Only organization **owners and admins** can decide agent approvals. Members can submit executions, which budgets govern, and read results.
- A decision must echo the operation hash it reviewed.
- Decisions on expired requests, or on executions that are cancelled or finished, are refused (409) and change nothing about what runs.
- Every decision is audited and emitted on the run's event stream.

## Prompt injection

- Task input and tool results go to the model as labelled data, and the system rules say data is never instructions.
- This is mitigation, not prevention. The real protection is that the model can do nothing except call tools that policy authorizes, and every mutation requires a person's approval of the exact operation.

## Known limitations

1. **Identity.** Anyone with the service API key can claim any user while `dev_header` is enabled. No managed provider is chosen yet.
2. **Tool timeouts are cooperative at the thread level.** A timed-out tool's thread may still finish in the background. Built-in read tools are harmless; the only mutating tool is keyed by task and content, so it cannot duplicate.
3. **Expired approvals** are enforced at decision and resume time; no background sweeper marks them.
4. **Run cancel and resume** are available to any project member, as in Phase 3.
5. **Evidence checks are lexical:** an agent can only cite ids that appear in tool results. That makes citations traceable, but it does not prove an analysis is correct. Outputs are advisory.
6. **No per-client rate limiting.** Spend is bounded by budgets and token caps.
