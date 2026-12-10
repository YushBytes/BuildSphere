# Technical architecture — existing evidence and proposed V3 design

## Existing verified source structure

`api.py` composes FastAPI routers and common middleware. Routes delegate through platform authorization to domain/workflow services. `src/boom/engine` persists jobs, tasks, events and fenced leases; `src/workflows/worker.py` composes handlers. SQLAlchemy/Alembic serve PostgreSQL and disposable SQLite. Artifacts and repository blobs use tenant/project-contained storage. The Next frontend proxies requests with server-held service credentials and uses React Query, typed API contracts, CodeMirror and Three.js.

```mermaid
flowchart LR
  Browser --> Next[Next application and same-origin proxy]
  Next --> API[FastAPI and authorization]
  API --> SQL[(SQLAlchemy database)]
  API --> Store[Artifact and snapshot storage]
  Worker[Boom worker] --> SQL
  Worker --> Static[Deterministic repository analysis]
  Worker --> Metered[Metered LLM abstraction]
  Metered --> Gemini[Configured Gemini or test fake]
  Worker --> Sandbox[Disabled, fake or Docker adapter]
```

This is existing structure, not evidence that every external edge works. The audit exercised local static import and analysis; provider/security bounds remain in the audit.

## Proposed V3 modular architecture — not implemented

```mermaid
flowchart TD
  UI[Seven project destinations and unified guide] --> Context[Version-aware project context]
  UI --> Scene[Shared deterministic 3D and accessible 2D renderer]
  Context --> API[Account-authorized application API]
  API --> Intel[Shared project intelligence and evidence validation]
  Intel --> DB[(Users, projects, versions, findings and job records)]
  Intel --> Blobs[Scoped immutable source and evidence storage]
  Intel --> Retrieval[Deterministic indexes and local retrieval]
  Intel --> Models[Local provider abstraction and scheduler]
  API --> Queue[Durable jobs and cancellation]
  Queue --> Analyze[Static analysis worker]
  Queue --> Voice[Consent-controlled local speech pipeline]
  Queue --> BrowserLab[Authorized browser testing worker]
  Queue --> APILab[Authorized API testing worker]
  Queue --> Preview[Isolated private preview execution]
  BrowserLab --> Evidence[Observed artifacts and redacted traces]
  APILab --> Evidence
  Preview --> Evidence
  Evidence --> Intel
```

Use a modular monolith/control plane with isolated execution/browser workers where risk requires it. Do not introduce services merely because boxes appear above. Keep existing DB-backed Boom jobs initially; Valkey is a candidate only if measured queues/caches justify it. Existing deterministic indexes precede any embedding dependency. No new dependency is selected by this diagram.

## Boundary and data contracts

Proposed request context: account, internal tenant, project, immutable version/snapshot, objective, page, selected component/source/finding and permission scope. Server resolves ownership; browser state never grants access. Source citations bind exact snapshot, normalized path, blob hash and line range. ZIP sources use archive/manifest hashes without inventing a Git commit SHA.

Proposed evidence envelope: stable ID, schema version, evidence kind (source-confirmed/runtime-observed/deterministically-tested/AI-inferred/contradictory/unverified), producing tool/model version, source or runtime target, project version, timestamp, integrity hash, redaction policy and limitations. Finding identity and lifecycle are distinct from one detection run. Validate references before persistence and before UI/voice actions. Never execute LLM-generated graphics code.

Conceptual entities: users, projects, versions, source files, components, relationships, functionalities, stories, conversations, test plans/runs/results, findings, evidence, previews, service instances, supported checkpoints, release assessments and jobs. Normalize only where query/integrity requirements justify tables. See [database migration plan](phases/phase-00/DATABASE_AND_AUTH_AUDIT.md).

## Reuse, isolation and observability

Reuse `BlobStore`, `RepositorySnapshot`, graph querying, artifact integrity, Boom leases/events, identity resolver, usage ledger, Bench and diagnostic distinctions. Add shared context/evidence schemas, local inference adapter and resource scheduler in Phase 1; semantic functionality/story models, guide actions and validation labs follow their roadmap phases.

Keep static ingestion unable to execute imported code. Preview/browser/API jobs require explicit target and action authorization, private gateway, bounded egress, credentials scoped to disposable data, CPU/RAM/process/disk/time limits and verified cleanup. Unavailable isolation disables execution. Observability records request/job/evidence correlation, redacted logs, resource use, cancellation and per-provider timings without raw private source by default.

Storage deletion, retention, cancellation recovery, database rollback, version consistency, cross-account isolation and unsupported-stack behavior require acceptance tests. Architecture decisions remain proposals until phase-specific approval; diagrams do not authorize Phase 1.


## Phase 1 shared intelligence

Phase 1 adds an account-scoped view over immutable repository snapshots and the existing semantic graph. The local explanation workflow binds its work to one snapshot and completed analysis. [Shared context architecture](phases/phase-01/SHARED_CONTEXT_ARCHITECTURE.md)


## Phase 2 Observatory

A renderer-independent scene maps Phase 1 semantic entities and edges into version-validated, bounded districts. Three.js operates on this view model and emits selection events. [Graphics architecture](phases/phase-02/GRAPHICS_ENGINE_ARCHITECTURE.md)
