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

## Project Intelligence: from a repository to understanding (Phase 5)

```mermaid
sequenceDiagram
    actor U as User
    participant API as API
    participant DB as PostgreSQL
    participant W as Boom worker
    participant GH as api.github.com / codeload.github.com
    participant BS as Blob store

    alt public GitHub
        U->>API: POST /repository/imports/github {repository_url, ref?}
    else archive
        U->>API: POST /repository/imports/archive (raw .zip/.tar.gz, own size limit)
        API->>DB: archive artifact
    end
    API->>DB: run repository_analysis@1
    API-->>U: 202 run
    W->>GH: repository, commit (exact SHA), tarball (one validated redirect)
    W->>W: read archive in memory (paths, links, sizes, ratio checked); classify files
    W->>BS: store file contents by sha256 (secret-bearing files never stored)
    W->>DB: immutable snapshot (manifest hash) + inventory (fenced)
    loop inventory, static, dependencies, api_db, architecture, risks, graph, report
        W->>DB: cached for (snapshot, analyzer version)? reuse : compute
        W->>W: parse only (ast / heuristic regex / manifests); never execute
        W->>DB: step artifact, findings, graph nodes and edges (fenced)
    end
    U->>API: GET snapshots, reports, findings, docs, graph (search, traverse)
    U->>API: POST agent-executions {repository_analyst, analysis_id} (metered, read-only tools)
```

## Assembly Sandbox: from a snapshot to a verified build result (Phase 6)

```mermaid
sequenceDiagram
    actor U as User (or agent via sandbox.execute)
    participant API as API
    participant DB as PostgreSQL
    participant W as Boom worker (sandbox host)
    participant BS as Blob store
    participant RT as Container runtime (gVisor / runc)

    U->>API: POST /sandbox/workspaces {snapshot_id}
    API->>DB: workspace + file rows (copies of the snapshot manifest)
    U->>API: POST /sandbox/executions {workspace_revision, image, argv, limits, outputs}
    API->>API: validate (curated digest image, network none, env allowlist, limits)
    API->>DB: run sandbox_execution@1 + job (spec, spec_sha256)
    API-->>U: 202 job
    W->>BS: prepare: read blobs, re-hash, verify revision, build input tar
    alt approval required
        W->>DB: gate waits (SANDBOX_APPROVAL_REQUESTED)
        U->>API: POST /executions/{id}/approval {decision, spec_sha256} (owner/admin)
    end
    W->>W: execute: recompute spec hash, check approval + revision, verify runtime (fail closed), acquire slots
    W->>RT: volume (input, read-only) + container (no network, read-only root, caps dropped, uid 65534, limits)
    RT-->>W: bounded result tar on stdout (logs, exit code, out/)
    W->>RT: kill on deadline/cancel; remove container + volume; verify nothing remains
    W->>W: collect: safe archive reader, declared outputs only
    W->>DB: artifacts (logs, outputs, result) with hashes + provenance; events (fenced)
    U->>API: GET execution, logs, artifacts (hash-verified download)
```

## Quality Guardian: from a frozen input to a gate decision (Phase 7)

```mermaid
sequenceDiagram
    actor U as User
    participant API as API
    participant DB as PostgreSQL
    participant W as Boom worker
    participant SB as Assembly Sandbox (sandbox_execution@1)

    U->>API: POST /quality/runs {snapshot_id | workspace_id + revision, profile}
    API->>DB: private verification workspace (frozen copy) + quality run + quality_verification@1
    W->>W: init: re-hash every blob, verify revision (else BLOCKED)
    W->>DB: plan: checks + exact sandbox requests + plan_sha256 (QUALITY_PLAN_CREATED)
    W->>W: static families (secrets, SAST, dependencies, API, migrations graph, architecture, a11y): no execution
    alt plan executes code
        U->>API: POST /runs/{id}/approval {plan_sha256} (owner/admin)
    end
    W->>SB: build/tests/lint/migrations: create_execution(..., approval_source=quality_plan) then suspend
    SB-->>W: run finished -> post-commit hook -> release_suspended
    W->>DB: parse harness reports (JUnit, ruff, mypy, Alembic) -> checks, findings, evidence (fenced)
    W->>DB: evidence (lifecycle states) -> gate (FAIL > BLOCKED > INCOMPLETE > N/A > PASS) -> reports (artifacts) -> cleanup
    U->>API: GET checks, findings, gate, report; PUT waivers (admin, audited); GET compare
```

## Recovery Engine: from a quality finding to a verified repair (Phase 8)

```mermaid
sequenceDiagram
    actor U as Owner/admin
    participant API as API
    participant W as Boom worker
    participant AG as Agents (metered, read-only tools)
    participant SB as Assembly Sandbox
    participant QG as Quality Guardian

    U->>API: POST /recovery/cases/from-quality {quality_run_id, finding_ids}
    API->>W: recovery_analysis@1 (immutable base workspace from the verified manifest)
    W->>W: context (scoped, redacted) -> classify (deterministic)
    W->>AG: diagnose: root_cause_analyst (hypotheses, labelled) if needed
    W->>AG: propose: deterministic generator or repair_planner
    W->>W: validate: paths, scope, stale base, limits, risk -> proposal hash (PROPOSAL_READY)
    U->>API: request-approval; approval {proposal_sha256, acknowledge_high_risk}
    U->>API: POST /start -> recovery_repair@1
    W->>SB: apply: patch harness job (spec hash covers the patch) -> outputs
    W->>W: capture: verify every hash -> NEW revision in a repair workspace
    W->>QG: verify: quality run on exactly that revision (delegated plan approval)
    QG-->>W: checks, findings, gate
    W->>W: compare (line-mapped) -> outcome -> rollback (policy) -> report -> cleanup
```

## Delivery Platform: from a verified revision to a verified deployment (Phase 9)

```mermaid
sequenceDiagram
    actor U as Owner/admin
    participant API as API
    participant W as Boom worker
    participant RP as Repository provider (GitHub / fake)
    participant SB as Assembly Sandbox
    participant DP as Deployment provider (fake only)

    U->>API: POST /delivery/cases {quality_run_id, repository_id, recovery_case_id?}
    API->>W: repository_delivery@1
    W->>W: validate: eligibility (gate PASS on the exact revision, VERIFIED recovery, allow lists)
    W->>RP: branch heads + target tree
    W->>W: change set vs target head (conflicts, paths, symlinks, binary, secrets, deletions) -> hash
    U->>API: POST /cases/{id}/approval {changeset_sha256}
    W->>RP: apply: head unchanged? -> commit (verified object by object) -> new branch / fast-forward (never forced)
    U->>API: POST /cases/{id}/releases -> release_workflow@1
    W->>SB: build harness job on the verified revision (network none)
    W->>W: collect: archive hash + every member == revision manifest -> provenance
    U->>API: POST /releases/{id}/approval (required for production)
    U->>API: POST /cases/{id}/deployments -> deployment_workflow@1
    U->>API: POST /deployments/{id}/approval {plan_sha256} (production: always)
    W->>DP: submit (idempotent; secrets resolved at use, fail closed) -> status (artifact hash must match)
    W->>W: verify: provider health + SSRF-guarded HTTP check -> SUCCEEDED / NEEDS_HUMAN_REVIEW / FAILED -> rollback
```
