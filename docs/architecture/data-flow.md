# Data flow

## Engineering Brief: from idea to an approved specification (Phase 3)

```mermaid
sequenceDiagram
    actor U as User
    actor A as Owner/admin
    participant API as API
    participant DB as PostgreSQL
    participant W as Boom worker
    participant M as MeteredLLMClient
    participant L as LLM provider

    U->>API: PUT /intelligence/idea
    API->>DB: idea revision + audit
    U->>API: POST /intelligence/brief-runs (Idempotency-Key)
    API->>DB: run + tasks (requirements READY), RUN_CREATED
    API-->>U: 202 run
    loop each ready task
        W->>DB: claim (lease, fencing token), attempt row
        W->>W: skip if artifact already fresh
        W->>M: generate (scoped to org/project/user/run/task/attempt)
        M->>DB: reserve against budgets (locked) or deny
        M->>L: one attempt
        M->>DB: settle (actual or estimated usage)
        W->>DB: artifact (producer_task_id), complete (fenced), events
    end
    W->>DB: snapshot (hashed, based_on), gate evaluates
    alt snapshot not ready
        DB-->>U: run completed, approval "not_ready" (answer clarifications, run again)
    else ready
        DB-->>U: run waiting_approval
        A->>API: POST /brief-runs/{id}/approval {decision, content_sha256}
        API->>DB: approval bound to snapshot id + hash; gate resolved
    end
    U->>API: POST /planning-runs {snapshot_version}
    API->>API: accept_snapshot (hash, contract, readiness, approval, currency)
    W->>W: accept_snapshot again, build deterministic plan
    W->>DB: artifact record (sha256); blob in workspace
```

Key properties:

- **Traceability.** Requirements carry `origin`, plus a verified `source_excerpt` for explicit ones. Every artifact records `idea_revision` and `based_on` (idea, clarification revision, upstream versions). Plans record the snapshot version and hash.
- **Freshness.** A new idea revision, newly resolved clarifications or an upstream change makes dependents stale. Brief runs regenerate only stale steps.
- **Readiness.** Planning is blocked by missing or stale artifacts, broken references, open blocking clarifications, a `not_feasible` verdict, a missing or mismatched approval, or a project that changed after the snapshot.
- **Spend.** No provider attempt happens without a successful reservation (ADR-008).
- **Events.** Each run has a gapless, ordered event stream (`GET /v1/projects/{id}/runs/{run}/events`, resumable with `Last-Event-ID`).

Details: [`boom-engine.md`](boom-engine.md), [`intelligence-architecture.md`](intelligence-architecture.md), [`../api/workflows-api.md`](../api/workflows-api.md).
