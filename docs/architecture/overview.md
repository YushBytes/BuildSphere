# Architecture overview

BuildSphere is planned as eight systems (see [`../roadmap/ROADMAP.md`](../roadmap/ROADMAP.md)). This page describes what **exists in the repository today** (after Phase 3) and how it fits that plan.

```mermaid
flowchart LR
    Client["API clients<br/>(no UI yet)"] -->|"X-API-Key, X-User-Id (dev stub)"| API
    subgraph API["FastAPI process (api.py)"]
        PL["Platform API<br/>/platform/..."]
        IN["Intelligence API<br/>/v1/projects/{id}/intelligence/..."]
        WF["Brief / planning runs<br/>src/workflows/api.py"]
        RU["Runs, usage, artifacts<br/>/v1/projects/{id}/runs|usage|artifacts"]
        RT["Retired routes -> 410"]
    end
    PL --> PS["src/platform"]
    IN --> IS["src/intelligence<br/>(no LLM calls in the API process)"]
    WF -->|create run| Q[("boom_workflow_runs / boom_tasks<br/>= durable queue")]
    W["Boom workers<br/>python -m src.workflows.worker"] --> Q
    W --> H["src/workflows handlers"]
    H --> IS
    H --> PLN["src/boom/planning.py<br/>+ specification_intake"]
    H --> M["MeteredLLMClient<br/>src/llm/metering.py"]
    M --> LED[("usage_ledger / usage_budgets")]
    M --> Gemini["Google Gemini<br/>(google-genai)"]
    PLN --> ART[("artifacts + blob store")]
    PS --> DB[("PostgreSQL")]
    Q --- DB
    LED --- DB
```

| System | In the repository | State |
|---|---|---|
| 1. BuildSphere Intelligence | `src/intelligence`, `src/llm` | **Implemented (Phases 2–3)**: generation runs asynchronously through Boom, metered per attempt, with hashed snapshots and human approval. See [`intelligence-architecture.md`](intelligence-architecture.md) |
| 2. Project Intelligence | `src/project_intel`, `src/workflows/project_intel*.py` | **Implemented (Phase 5)**: public GitHub and archive import into immutable snapshots, static analysis without execution, architecture reconstruction, risks, Project X-Ray graph. See [`project-intelligence.md`](project-intelligence.md) |
| 3. Boom Engine | `src/boom`, `src/workflows` | **Implemented (Phase 3)**: generic durable task orchestration (DAGs, leases, fencing, retries, deadlines, cancellation, resume, ordered events) and a deterministic planning workflow. See [`boom-engine.md`](boom-engine.md) |
| 4. Agent Runtime | `src/agents`, `src/workflows/agents*.py` | **Implemented (Phase 4)**: bounded, metered, approval-gated agents inside Boom tasks. See [`agent-runtime.md`](agent-runtime.md) |
| 5. Assembly Sandbox | `src/sandbox`, `src/workflows/sandbox*.py` | **Implemented (Phase 6)**: workspaces from snapshots; argv commands in isolated containers (gVisor in production) with no network and enforced limits; per-operation approval; Boom-driven; hashed artifacts; reconciliation. See [`assembly-sandbox.md`](assembly-sandbox.md) |
| 6. Quality Guardian | `src/quality`, `src/workflows/quality*.py` | **Implemented (Phase 7)**: evidence-driven verification of a frozen input; versioned profiles; execution checks as Assembly Sandbox jobs approved per plan hash; static secret, security, dependency, API, migration, architecture and accessibility checks; deterministic gate where missing evidence never passes; JSON/Markdown reports. See [`quality-guardian.md`](quality-guardian.md) |
| 7. Recovery Engine | `src/recovery`, `src/workflows/recovery*.py` | **Implemented (Phase 8)**: cases from Quality Guardian evidence; deterministic classification; diagnosis separating facts from AI hypotheses; structured, hash-bound patches with deterministic risk; exact owner/admin approval; application in the Assembly Sandbox; independent Quality Guardian verification with line-mapped regression comparison; rollback. See [`recovery-engine.md`](recovery-engine.md) |
| 8. Delivery Platform | `src/delivery`, `src/workflows/delivery*.py` | **Implemented (Phase 9)**: delivery cases bound to a Quality Guardian gate on the exact revision (and a VERIFIED recovery case for repairs); deterministic eligibility with audited waivers only; hash-bound change sets with conflict and stale-target detection; approved commits on dedicated branches, never forced; releases with deterministic identities; Python source-archive builds in the Assembly Sandbox with verified provenance; provider-neutral deployments (only a deterministic fake provider; no live provider) with production approval, SSRF-guarded health checks and verified rollback; a fail-closed credential boundary (no vault selected). See [`delivery-platform.md`](delivery-platform.md) |

Further reading:

- [`system-design.md`](system-design.md): components, boundaries, tenancy, security model
- [`data-flow.md`](data-flow.md): request and data flows
- [`technology-stack.md`](technology-stack.md): technologies and why
- [`boom-engine.md`](boom-engine.md): Boom Engine design
- [`agent-runtime.md`](agent-runtime.md): Agent Runtime design
- [`project-intelligence.md`](project-intelligence.md): Project Intelligence design
- [`assembly-sandbox.md`](assembly-sandbox.md): Assembly Sandbox design
- [`quality-guardian.md`](quality-guardian.md): Quality Guardian design
- [`recovery-engine.md`](recovery-engine.md): Recovery Engine design
- [`delivery-platform.md`](delivery-platform.md): Delivery Platform design
- [`user-experience-platform.md`](user-experience-platform.md): the web application (Phase 10)
- [`END_TO_END_INTEGRATION.md`](END_TO_END_INTEGRATION.md): how the systems compose; hand-off, hash and ownership rules (Phase 11)
- [`PRODUCTION_SECURITY_ARCHITECTURE.md`](PRODUCTION_SECURITY_ARCHITECTURE.md): identity, sessions, secrets, providers, rate limits, startup validation (Phase 12)
- [`BUILDSPHERE_BENCH.md`](BUILDSPHERE_BENCH.md): the evaluation framework (Phase 12)
- [`../decisions/`](../decisions/): architecture decision records (ADR-001 to ADR-017)
