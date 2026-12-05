# End-to-end integration architecture

How BuildSphere's systems compose into one lifecycle, and the rules that keep each hand-off trustworthy. The
per-system designs are in this folder; this document covers only what happens between them.

## The lifecycle

```
idea ─► Engineering Brief ─(owner/admin approves snapshot hash)─► engineering plan
                                                                       │
repository import ─► snapshot (manifest hash) ─► analysis / X-Ray      │
        │                                                              ▼
        └──────────────► Quality Guardian ─(plan hash approved)─► gate PASS │ FAIL │ BLOCKED │ INCOMPLETE │ NOT_APPLICABLE
                                   │ FAIL (finding ids)
                                   ▼
                         Recovery Engine ─► diagnosis (evidence) ─► proposal ─(proposal hash approved)─►
                         sandboxed patch ─► independent Quality verification (PASS on expected revision) ─► VERIFIED
                                   │
                                   ▼
                         Delivery ─► eligibility ─► change set ─(change-set hash approved)─► commit + push
                                   ─► sandbox release build ─(artifact hash approved)─► release
                                   ─► deployment plan ─(plan hash approved; required for production)─► deploy ─► health
```

All long-running work runs in one engine, Boom. The Agent Runtime provides read-only, metered, advisory agents at
several points; agents can propose but never approve.

## Integration rules

1. **Identifiers flow, not copies.** Each system receives the previous system's identifiers (snapshot id, quality run
   id, finding ids, recovery case id) and re-reads the authoritative record. It never trusts data embedded in a
   request.
2. **Every approval binds a hash.** Brief snapshot, quality plan, sandbox spec, agent operation, recovery proposal,
   change set, release artifact and deployment plan approvals each carry the exact hash. A mismatch is `409`.
   Approvals are single-use: replaying a decision is `409`.
3. **Hashes are re-verified downstream.** Delivery recomputes the verified revision from the quality input manifest.
   The release artifact is re-hashed before approval and again before deployment. Tampering fails closed with a
   recorded reason (`SOURCE_REVISION_INVALID`, `artifact_integrity_failed`, `ARTIFACT_INTEGRITY_FAILED`) and nothing
   is written or deployed.
4. **Delegated execution is traceable.** A sandbox job started on behalf of another system records `approval_source`
   (`quality_plan:<run>`, `recovery:<case>:<hash prefix>`, `delivery:<case>:<hash prefix>`, `agent:<execution>`), so
   every execution leads back to the human decision that authorized it.
5. **The owning system controls its runs.** Workflows registered by Sandbox, Quality, Recovery and Delivery carry an
   owner (`Registry.set_workflow_owner`). The generic `/runs/{id}/cancel` and `/resume` refuse them with
   `409 managed_by_domain` and name the owner, so cancellation always updates domain state and applies the owner's
   role rules. `RunRead.managed_by` exposes ownership to clients. Briefs, plans, repository analysis and agent runs
   are generic.
6. **Lost wake-ups are recoverable.** Every system that suspends on a human decision has a `reconcile` endpoint that
   wakes runs whose decision was recorded but whose wake-up was lost. Reconciling repeatedly is harmless.
7. **Failure is never success.** FAIL, BLOCKED and INCOMPLETE gates, unverified repairs, unavailable providers and
   failed health checks each stop the lifecycle at the point they occur, with a code and a plain message.
8. **Fakes are labelled.** Deterministic providers report `available` and are excluded from `live_*` capability lists.
   Reports state "NOT a live repository/deployment", and the UI shows "fake · not live".
9. **Tenancy is checked at every route.** Every project-scoped route resolves the project through the caller's
   membership. Resource lookups also filter by project (and organization), so an id from another project is `404`.

## Frontend integration

The browser talks only to the Next.js server proxy (`/api/bs/*`), which:

- holds the API key and the identity;
- forwards only allow-listed API prefixes;
- forwards no browser cookies;
- marks every response inert (`Content-Security-Policy: default-src 'none'; sandbox`, `nosniff`).

The backend makes every authorization decision; the UI only reflects it. A `401` from any request sends the person to
onboarding with an explanation. Runs owned by a domain system show "Managed by …" and link to that system instead of
offering generic controls. The Approval Center lists pending items from each system, including agent tool approvals
(`GET /v1/projects/{id}/agent-approvals`, read-only). It links to the owning page for the decision and never approves
anything itself.

## Observability and correlation

| Correlation | Where |
|---|---|
| Run → tasks → attempts → events | Boom (`/runs/{id}`, `/runs/{id}/events` SSE) |
| Domain record → run | `run_id` / `analysis_run_id` / `validation_run_id` / `build_run_id` on every domain record |
| Sandbox job → authorizing decision | `approval_source` |
| Release → evidence | Provenance: quality run, recovery case, commit, artifact hash |
| Delivery → whole chain | `/delivery/cases/{id}/report` → `chain` (source, quality, recovery, eligibility, approvals, repository, releases, deployments) |
| Human decisions | Project audit log (actor, action, target, hash) |
| Model usage | Agent execution usage (requests, tokens, cost) and organization budgets |

## Limits

There is no production authentication (development identity only, ADR-012), no secrets vault and no live repository
or deployment providers (ADR-018). These are tracked in [`../roadmap/PHASE_STATUS.md`](../roadmap/PHASE_STATUS.md).
