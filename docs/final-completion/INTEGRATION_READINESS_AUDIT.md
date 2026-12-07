# Integration readiness audit

## Current integration path

`Browser → Next.js server → allow-listed same-origin proxy → FastAPI API → PostgreSQL / Boom worker → bounded provider adapters`.

The API service key and upstream URL stay on the server. In OIDC mode the web server stores the opaque session in an httpOnly cookie and sends it to the API as a Bearer token. Development mode uses a clearly unverified `X-User-Id` stub and must not be exposed to real users. TanStack Query owns browser state; Boom uses persisted run/task/event data and resumable SSE.

## System joins

| From → to | Interface and invariant | Evidence | Remaining external gap |
|---|---|---|---|
| Idea → Intelligence → Boom | Versioned structured contracts, provenance, usage reservation, no run before approval where required | `tests/intelligence/`, `tests/workflows/`, canonical `tests/integration/test_lifecycle.py` | Configured LLM results are not quality evidence until a provider and budget are authorized. |
| Repository → Project Intelligence → X-Ray | Public/archive import to immutable snapshot; analysis and graph cite snapshot ids; depth-limited graph traversal | `tests/project_intel/`, graph API tests, frontend tests and E2E | Private import and deeper non-Python semantic analysis deferred. |
| Agent → tools → approvals/Boom | Central tool policy, bounded calls and operation/input hash approval; agents do not run project code | `tests/agents/`, `tests/security/`, Compose agent smoke | Live LLM provider remains unconfigured; persistent agent memory deferred. |
| Boom → Assembly Sandbox | Domain-owned runs, immutable job spec/hash, approval, worker execution, artifact collection and reconciliation | `tests/sandbox/`, cross-system tests, gVisor CI job, Compose smoke | Dedicated hardened worker host is not provisioned; no network egress or preview. |
| Quality → Recovery → Quality | Evidence-bound findings/gate → hash-bound proposal → approval → sandbox patch → independent verification | `tests/quality/`, `tests/recovery/`, canonical lifecycle and gVisor job | Python-focused execution and supported patch types; external advisory bundle operations. |
| Quality/Recovery → Delivery → release/deployment | Exact revision and hashes, gate/verified repair, immutable build artifact and provenance; fake providers explicitly labelled | `tests/delivery/`, integration test, real sandbox release-build CI; Docker live API E2E | Live GitHub App not exercised; live deployment adapter does not exist. |
| Frontend → API | Captured fixture E2E on desktop/mobile; separate Compose E2E uses real API/PostgreSQL/worker without interception | `web/e2e/`, `web/e2e-live/`, current frontend and Docker CI jobs | External IdP/provider flows are not covered by the local captured suite. |

## Lifecycle coverage

The canonical integration scenario in `tests/integration/test_lifecycle.py` covers idea, clarification, approved specification, planning, repository snapshot/import, analysis, Quality gate, Recovery proposal and approval, sandbox application, independent verification, delivery changeset approval, release build and approval, fake deployment, health and audit. `test_tenant_isolation.py` substitutes foreign tenant identifiers across the OpenAPI project route matrix. `test_cross_system.py` exercises lost wakeups, replay, tampering, failures and cancellation.

This is strong workflow integration evidence, but it is not a live external-provider verification, a production-scale capacity test, or an independent accessibility/security certification.
