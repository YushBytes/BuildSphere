# API and data contracts

All paths below begin `/v1/projects/{project}/repository` and require existing authorization.

| Operation | Contract |
|---|---|
| GET `/snapshots/{version}/analyses/{analysis}/understanding` | Bounded catalog, counts, source scope, current-analyzer flag, coverage and unknowns; private/no-store |
| GET `/snapshots/{version}/analyses/{analysis}/understanding/check?topic_id=...` | Optional actual-source location question; unavailable when ambiguous |
| POST same `/understanding/check` | `{topic_id, answer}` validated against current source; feedback and proof |
| GET same `/semantic?focus=...&include_context=true` | Existing semantic graph, bounded selected neighborhood/context, full counts and truncation |
| GET same `/evidence/{symbol}?start_line=...` | Existing hash-verified excerpt with validated optional line hint |
| POST `/explanations` | Existing job API extended with purpose/depth/topic/step, explicit regenerate and saved-only lookup |
| GET `/explanations/{run}` | Existing job, integrity-checked result and error state |
| POST `/explanations/{run}/cancel` | Existing authorized cancellation |

No new database tables or migrations. Existing graph rows, artifacts, Boom workflow tasks, snapshots and browser preferences are reused. New optional fields preserve older ordinary-source request semantics. Analyzer `pi-2.3` invalidates parser/report reuse after excluding one-argument JavaScript configuration getters from route registration.
