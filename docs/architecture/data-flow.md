# Data flow

## Intelligence: from idea to specification

```mermaid
sequenceDiagram
    actor U as User
    participant API as Intelligence API
    participant S as IntelligenceService
    participant E as engine.generate_structured
    participant L as LLM provider
    participant DB as PostgreSQL

    U->>API: PUT /idea (IdeaInput)
    API->>S: submit_idea
    S->>DB: insert idea revision (if changed) + audit
    U->>API: POST /requirements/generate
    S->>DB: read idea + answered clarifications
    S->>DB: COMMIT (no transaction held during the LLM call)
    S->>E: RequirementSet task
    E->>L: complete(system, prompt, schema)
    L-->>E: JSON text
    E->>E: parse + schema + domain checks (<=1 repair)
    E-->>S: validated RequirementSet
    S->>S: verify "explicit" origins against the input
    S->>DB: insert artifact v(n) {based_on: idea} + audit, COMMIT
    U->>API: POST /clarifications/generate
    S->>S: deterministic rules + model questions, dedupe
    S->>DB: insert questions + clarification_round artifact
    U->>API: POST /clarifications/answers
    S->>DB: answers (history kept)
    U->>API: POST /srs|feasibility|technology|architecture/generate
    S->>DB: artifacts {based_on: requirements v(n)[, technology v(m)]}
    U->>API: GET /specification
    S->>S: assemble ProjectSpecification + validate readiness
    U->>API: POST /specification/snapshots
    S->>DB: freeze specification artifact
```

Key properties:

- **Traceability.** Requirements carry `origin`, and `source_excerpt` for explicit ones (verified against the user's input). Every artifact records `idea_revision` and `based_on`. Artifacts reference requirement ids, and those references are validated against the requirement set they were derived from.
- **Staleness.** When requirements are regenerated or edited, derived artifacts become stale. The specification validator reports `STALE_*` errors until they are regenerated.
- **Readiness.** Planning is blocked by missing or stale artifacts, broken references, open blocking clarifications, or a `not_feasible` verdict.

## Boom: run execution

```mermaid
flowchart LR
    C["POST /platform/projects/{id}/runs"] --> R[("boom_runs<br/>PENDING")]
    W["worker: claim_next (CAS)"] --> R
    W --> X["executor: intent -> figma -> generate -> validate (stub)"]
    X --> EV[("boom_events")]
    EV --> SSE["GET .../events (SSE, resumable)"]
    X -->|"generate_project(output_name=boom-run-ID)"| FS[("WORKSPACE_ROOT")]
```

Details are in [`boom-engine.md`](boom-engine.md). The Intelligence → Boom handoff is a **contract**, not yet a pipeline: `src/boom/specification_intake.accept_specification()` validates a specification snapshot. Planning from it is Phase 3.
