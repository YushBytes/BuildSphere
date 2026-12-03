# BuildSphere Intelligence architecture

BuildSphere Intelligence turns a raw software idea into **structured, validated, versioned and traceable** engineering artifacts, plus a machine-readable project specification for Boom Engine. It never generates or executes application code.

## Modules

| Module | Responsibility | Code |
|---|---|---|
| A. Idea intake | Accepts partial or unstructured input (only title and description required); immutable revisions | `contracts.IdeaInput`, `service.submit_idea` |
| B. Requirement extraction | Roles, core/supporting features, FR/NFR/BR/CON requirements, user stories, assumptions, dependencies, risks, acceptance criteria | `contracts.RequirementSet`, `service.generate_requirements` |
| C. Ambiguity detection and clarification | Deterministic rules + model questions; answers (with history) and dismissals; answers feed later prompts | `ambiguity.py`, `service.generate_clarifications` |
| D. SRS | 21-section SRS, versioned; requirement sections assembled from the requirement set, narrative authored by the model; Markdown export | `srs.py`, `contracts.SrsDocument` |
| E. Feasibility | Seven dimensions, evidence vs estimate, ranged effort only with assumptions | `contracts.FeasibilityReport` |
| F. Technology | Ten categories, each with rationale, trade-offs, alternatives and linked requirements; `not_needed` allowed | `contracts.TechnologyStack` |
| G. Architecture | Components, dependencies, data flows, integrations, data model, API and security boundaries, deployment, decisions; Mermaid diagram derived deterministically | `contracts.ArchitectureSpec`, `mermaid.py` |
| H. Boom contract | `ProjectSpecification` v1 + readiness validation + snapshots; Boom intake | `contracts/`, `validation.py`, `src/boom/specification_intake.py` |

## Requirement provenance

Every requirement, role, feature and story carries an **origin**:

| Origin | Meaning | Enforcement |
|---|---|---|
| `explicit` | The user stated it | Must carry a `source_excerpt`; the service verifies the excerpt appears in the idea or a clarification answer. If it doesn't, the item is **relabeled `inferred`** and a warning is stored with the artifact |
| `inferred` | A reasonable deduction | Requires a `rationale` |
| `recommendation` | A suggestion from BuildSphere | Requires a `rationale` |

Unresolved questions live as open clarifications. Accepted gaps become explicit **assumptions** (`ASM-xxx`). The specification validator warns about `must` requirements that the user never stated.

## Structured generation (`engine.py`)

```
prompt (data blocks) -> provider.complete(system, prompt, JSON schema)
   -> strict JSON parse -> Pydantic contract -> domain checks (reference integrity)
   -> ok: GenerationResult(value, provider, model, usage, attempts)
   -> invalid: one repair attempt listing the issues (paths + constraint messages)
   -> still invalid: IntelligenceOutputError (HTTP 502); nothing persisted
```

- Contracts reject internal inconsistency: duplicate ids, unknown references, wrong id prefixes, functional requirements without acceptance criteria, missing feasibility dimensions or technology categories, and recommendations without trade-offs.
- Domain checks reject references to requirements outside the current set.
- Raw model output never reaches exceptions, API responses, logs or artifacts.

## Prompt-injection boundary

User input and earlier artifacts are embedded as JSON inside `<data name="...">` blocks. The system instruction says data is never to be obeyed. Closing-tag sequences in user content are neutralized. This reduces injection risk but does not eliminate it. The real guarantee is downstream: **model output is only ever data**, it is validated against strict contracts, and nothing generated is executed.

## Versioning and staleness

```mermaid
flowchart LR
    I["idea r1..rN"] --> R["requirements v1..vN<br/>based_on: idea"]
    R --> S["srs v*<br/>based_on: requirements"]
    R --> F["feasibility v*"]
    R --> T["technology v*"]
    R --> A["architecture v*<br/>based_on: requirements (+ technology)"]
    S & F & T & A --> P["specification snapshot<br/>based_on: all"]
```

An artifact whose `based_on.requirements` differs from the latest requirements version is **stale**. The overview flags it, and the validator blocks planning until it is regenerated. Architecture uses the technology stack only if that stack was derived from the current requirements.

## Persistence

See [ADR-004](../decisions/ADR-004-intelligence-artifact-storage.md) for the design choices. Migration `7c3d9e4a1f20` adds:

| Table | Purpose | Key constraints |
|---|---|---|
| `intelligence_idea_revisions` | Original input, immutable | `UNIQUE(project_id, revision)`; FK project `CASCADE` |
| `intelligence_artifacts` | Versioned documents | `UNIQUE(project_id, kind, version)`; index `(project_id, kind)`, `(project_id, created_at)` |
| `intelligence_clarification_questions` | Questions and their state | `UNIQUE(project_id, key)`; index on `status` |
| `intelligence_clarification_answers` | Answer history | FK question `CASCADE` |

## Limits and safeguards

| Safeguard | Setting / value |
|---|---|
| Input size | Idea description ≤ 10,000 chars, title ≤ 200, list sizes capped (e.g. ≤ 50 features); contract fields bounded |
| Generation budget | Usage ledger: every provider attempt reserved against configurable budgets (ADR-008) |
| Provider timeout / retries | `LLM_REQUEST_TIMEOUT_SECONDS` (60), `LLM_MAX_ATTEMPTS` (3) |
| Clarification rounds | ≤ 10 new questions per round; topics already asked are not repeated |
| Transactions | Read transaction committed before every provider call |

## What it does not do (yet)

- No UI, because the repository has no frontend.
- Since Phase 3, generation runs as Boom tasks (`engineering_brief@1`), not inside HTTP requests; the synchronous `/generate` routes return 410.
- No evaluation dataset or quality scoring of model output beyond validation.
- Only the Gemini adapter exists.
