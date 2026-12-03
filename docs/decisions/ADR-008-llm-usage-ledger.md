# ADR-008: A global LLM usage ledger with per-attempt reservation and configurable budgets

- **Status:** Accepted (2026-12-03)
- **Context:** Phase 2.5 finding S5. The Phase 2 limit counted only *successful* generations per project per hour, provider-internal retries were invisible, and some code paths could call the provider without any check. The product owner decided budgets must be configurable, with no hardcoded amount.

## Decision

- **Every provider attempt is metered.**
  - `MeteredLLMClient` (`src/llm/metering.py`) wraps a single-attempt provider (`get_provider()`, the only factory) and owns the retry loop.
  - For each attempt it: checks cancellation and deadline, then **reserves**, then makes one HTTP attempt, then **settles** with the actual or estimated usage, the outcome and the failure category.
  - A denied reservation means no provider call.
- **No bypass.**
  - `IntelligenceService` wraps every generation unless it is handed a `MeteredLLMClient` already. Boom tasks pass one scoped to the run, task and attempt.
  - An AST test fails if any module other than the metered call sites reaches the raw provider.
- **Ledger** (`usage_ledger`, migration `c4d5e6f7a8b9`): one row per attempt, holding:
  - organization, project, user, run, task and attempt;
  - provider and model;
  - reserved and actual tokens and cost;
  - `cost_known` and `usage_estimated`.
  Prompts, responses and secrets are never stored.
- **Budgets** (`usage_budgets`):
  - scope: `organization`, `project`, `member`, `run` or `task`;
  - period: `hour` (rolling), `day` or `month` (UTC calendar), or `total`;
  - optional limits on requests, tokens and cost (micro-units);
  - no rows are seeded and no amounts are hardcoded.
- **Atomic reservation**, in one short transaction:
  1. load the caller's applicable budgets (same organization, applicable scope ids);
  2. lock each with `UPDATE … lock_version+1` in id order;
  3. compute consumption (pending reservations at reserved size, settled rows at actual size);
  4. check every limit and the per-task and per-run token caps;
  5. insert the reservation.
  Concurrent reservations against one budget serialize, so a limit cannot be overrun. A 12-thread test against a limit of 5 runs on PostgreSQL in CI.
- **Policy** (`LLM_BUDGET_POLICY`):
  - `enforce` is the default and the only value allowed in production. It requires an enabled organization budget and otherwise returns `NO_BUDGET_CONFIGURED`.
  - `unrestricted` is for development. It still records every attempt, and it is refused at startup when `ENVIRONMENT=production`.
- **Fail closed:**
  - any reservation error denies the call (`RESERVATION_UNAVAILABLE`);
  - a cost limit with no configured model pricing denies (`PROVIDER_COST_UNKNOWN`);
  - a failed attempt with no reported usage is charged its full reservation.
- **Pricing** is optional configuration (`LLM_PRICING` JSON, per million tokens in micro-units). Cost is rounded up.
- **Idempotent settlement:** only `reserved` rows change.
- **APIs:**
  - budgets: `PUT`/`GET /platform/organizations/{id}/budgets`. Writes are owner/admin only. Project, run, task and member scope ids must belong to that organization.
  - usage: `GET /v1/projects/{id}/usage`, available to members.
  - denials map to `429 budget_exceeded` with `budget_code` on synchronous paths, and to the task error code in workflows.

## Consequences

- Operators must create an organization budget before any generation in production. An enabled budget with all limits empty is an explicit "unlimited" choice.
- Token estimates are conservative: about 3 characters per token, plus the output cap.
- Known gap: reservations orphaned by a crashed process stay `reserved` and keep counting at their reserved size. That is safe but pessimistic. A reconciliation sweep is planned work.
- Known gap: the per-task and per-run caps are checked under the budget locks only when budgets exist. Under `unrestricted` they are best-effort.
