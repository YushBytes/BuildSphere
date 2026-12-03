# Architecture overview

BuildSphere is planned as eight systems (see [`../roadmap/ROADMAP.md`](../roadmap/ROADMAP.md)). This page describes what **exists in the repository today** and how it fits that plan.

```mermaid
flowchart LR
    Client["API clients<br/>(no UI yet)"] -->|X-API-Key, X-User-Id| API
    subgraph API["FastAPI process (api.py)"]
        AI["Original AI endpoints<br/>/parse-intent, /generate-project, ..."]
        PL["Platform API<br/>/platform/..."]
        IN["Intelligence API<br/>/v1/projects/{id}/intelligence/..."]
    end
    PL --> PS["src/platform<br/>services + repositories"]
    IN --> IS["src/intelligence<br/>service, engine, contracts"]
    PL -->|runs| BQ[("boom_runs = queue")]
    W["Boom worker(s)<br/>src/boom/workers"] --> BQ
    IS --> LLM["src/llm<br/>provider interface"]
    AI --> LLM
    W --> AI
    LLM --> Gemini["Google Gemini<br/>(google-genai)"]
    PS --> DB[("PostgreSQL")]
    IS --> DB
    BQ --- DB
    IS -. "ProjectSpecification v1<br/>(contract)" .-> BI["src/boom/specification_intake.py"]
```

| System | In the repository | State |
|---|---|---|
| 1. BuildSphere Intelligence | `src/intelligence`, `src/llm` | **Implemented (Phase 2)**: see [`intelligence-architecture.md`](intelligence-architecture.md) |
| 2. Project Intelligence | — | Not started |
| 3. Boom Engine | `src/boom` | Linear four-stage pipeline with durable runs, leases, retries, events; contract intake for Intelligence specifications. Phase 3 evolves it |
| 4. Agent Runtime | — | Not started |
| 5. Assembly Sandbox | `src/code_generator` (templates only) | Not started. Generated code is written (path-contained) but never executed |
| 6. Quality Guardian | `src/self_healer/build_runner.py` (existence checks) | Not started |
| 7. Recovery Engine | `src/self_healer` (5 hard-coded patterns) | Prototype only |
| 8. Delivery Platform | `platform_credentials` table (schema only) | Not started |

Further reading:

- [`system-design.md`](system-design.md): components, boundaries, tenancy, security model
- [`data-flow.md`](data-flow.md): request and data flows
- [`technology-stack.md`](technology-stack.md): technologies and why
- [`boom-engine.md`](boom-engine.md): Boom Engine design
- [`../decisions/`](../decisions/): architecture decision records
