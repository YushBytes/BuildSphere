# Assembly Sandbox (Phase 6)

The Assembly Sandbox lets BuildSphere build, test and run project code in isolation. Decision record: [ADR-015](../decisions/ADR-015-assembly-sandbox.md).

## Components

| Module | Responsibility |
|---|---|
| `src/boom/sandbox_contract.py` | `SandboxJobSpec` versions 1.0 and 1.1. Version 1.1 adds `workspace`, `runtime_profile`, `purpose`, `snapshot_id`, `working_dir`, `approval_id` and `correlation_id`. The change is additive, and 1.0 documents still validate |
| `src/sandbox/models.py` | `sandbox_workspaces`, `sandbox_workspace_files`, `sandbox_jobs`, `sandbox_slots`; the job state machine |
| `src/sandbox/workspace.py` | Creating a workspace from a snapshot, read/write/delete, revision hashing, materialization to a verified tar |
| `src/sandbox/service.py` | Request validation, approval policy, spec building and hashing, concurrency slots, result parsing, artifact registration, reconciliation |
| `src/sandbox/runtime.py` | The `SandboxBackend` protocol, `PreparedJob`, `RunResult`, the fixed `BOOTSTRAP` script |
| `src/sandbox/docker_backend.py` | The only real backend (Docker Engine CLI). It is the only module in `src` allowed to import `subprocess`, which an AST test enforces |
| `src/sandbox/fake_backend.py` | A deterministic fake for tests and compose; it never starts a process |
| `src/workflows/sandbox.py` | Boom workflows `sandbox_execution@1` and `sandbox_reconcile@1`, and their handlers |
| `src/workflows/sandbox_api.py` | Tenant-scoped REST API ([reference](../api/assembly-sandbox-api.md)) |
| `src/workflows/sandbox_tools.py` | Agent tools `workspace.*@1` and `sandbox.*@1` |

## Data model

- **Workspace:** belongs to an organization and project, references a snapshot, and records:
  - `source_manifest_sha256`;
  - `revision` and `revision_sha256`;
  - status `active|expired|cleaned`;
  - counts and `expires_at`.

  Files are `(workspace_id, path)` rows holding the sha256 of a blob in the project's content-addressed store, `origin: snapshot|written` and the revision of their last change.
- **Job:** one row per Boom run (`run_id` unique). It holds:
  - `spec` and `spec_sha256`, the workspace revision and image;
  - approval fields (`requires_approval`, `approval_reasons`, `approved_spec_sha256`, `approved_by`, `approval_source`);
  - runtime results (`exit_code`, `failure_code`, `duration_ms`, `resources`, `attempts`);
  - artifact ids (`stdout`, `stderr`, outputs) and `cleanup_status`.
- **Slot:** `(scope_type, scope_id, slot)` is the primary key, so acquiring a slot is a race-free insert.

## Job lifecycle

```
queued → preparing → awaiting_approval → running → collecting → completed
                 \________________________/   │  \→ failed | expired | cancelling → cancelled
any terminal state → cleanup_failed (only if runtime resources could not be removed)
```

The allowed transitions are listed in `_TRANSITIONS` in `src/sandbox/models.py`. Illegal transitions raise an error. `failed → preparing|running` exists only for an explicit Boom resume.

## Execution flow (`sandbox_execution@1`)

1. **Submit (API or agent tool).**
   - The request is validated: curated image, network `none`, argv shape, environment allowlist, limits.
   - The workspace revision is checked, a 1.1 spec is built and hashed, and a Boom run is created (idempotent on `Idempotency-Key`). The job row is inserted with `SANDBOX_EXECUTION_REQUESTED`.
2. **`prepare`.** Materializes the workspace into a tar, re-verifying every blob hash and the revision (`SANDBOX_INPUT_MATERIALIZED`), and determines whether approval is needed.
3. **`approval` (gate).**
   - Passes when no approval is needed or the approved hash equals `spec_sha256`. Otherwise it waits (`SANDBOX_APPROVAL_REQUESTED`).
   - Owners and admins decide through the API by echoing the hash. Rejection cancels the job.
4. **`execute`.**
   - Recomputes the spec hash (`SPEC_TAMPERED`), checks the approval binding (`APPROVAL_MISMATCH`) and the workspace revision (`WORKSPACE_CHANGED`).
   - Calls `backend.verify()`, which fails closed, then acquires slots (`CONCURRENCY_LIMIT` is retryable) and builds a `PreparedJob`.
   - Runs the backend while heartbeating the lease. `should_stop` checks for lease loss and cancellation.
   - Cleans up in `finally` and records the result artifact (`SANDBOX_JOB_STARTED`, then `SANDBOX_JOB_FINISHED` or `SANDBOX_JOB_FAILED`).
5. **`collect`.** Parses the result through the safe archive reader, keeps declared outputs only, and registers logs and outputs as artifacts (`SANDBOX_ARTIFACTS_COLLECTED`).
6. **`cleanup`.** Verifies that no labelled runtime resource remains (`SANDBOX_WORKSPACE_CLEANED`, or `SANDBOX_CLEANUP_FAILED` with `cleanup_failed`).

`sandbox_reconcile@1` has one step. It removes orphan containers and volumes, fails `LOST` jobs, frees slots and expires workspaces (`SANDBOX_RECONCILED`).

## Docker backend

Each job runs two containers, both with the same isolation flags:

1. A **populate** container, with network none and all capabilities dropped. It extracts the input tar into a Docker-managed volume `bs-in-<job>`.
2. The **job** container `bs-job-<job>`.

The job container's flags:

```
--runtime <runsc|runc> --network none --read-only --cap-drop ALL --security-opt no-new-privileges=true
--ipc private --pids-limit N --memory M --memory-swap M --cpus C --ulimit nofile/nproc --log-driver none
--pull never --hostname sandbox --no-healthcheck --init --user 65534:65534
--mount type=volume,src=bs-in-<job>,dst=/workspace/src,readonly
--tmpfs /workspace/work:size=<disk_mib> --tmpfs /workspace/out:size=<max_output>,noexec --tmpfs /tmp:size=<tmp_mib>
--env K=V (explicit allowlisted values only) --label buildsphere.sandbox=1 --label buildsphere.job=... (project, org)
--entrypoint /bin/sh <image@sha256:...> -c BOOTSTRAP bs-bootstrap <argv...>
```

- **Bootstrap.** `BOOTSTRAP` copies `src` to `work` and runs `"$@"` in `BS_WORKDIR`. When the command returns, it kills every process the job left behind (`kill -KILL -1`); `--init` reaps them, so leftovers can neither exhaust the pids limit nor write into `out/` during collection. It keeps the first `BS_LOG_BYTES` of stdout and stderr together with the real byte counts and the exit code, then writes `tar -cf - .bs out` to stdout. The client reads that stream with a hard byte cap.
- **Deadline and cancellation.** Both end in `docker kill`. Killing the container's init kills every descendant.
- **Status mapping.** After the run, `docker inspect` reports `OOMKilled`. Results are classified as `completed`, `expired` (`DEADLINE_EXCEEDED`), `cancelled`, `failed` with `OUTPUT_LIMIT_EXCEEDED`, `MEMORY_LIMIT_EXCEEDED`, `SANDBOX_ERROR`, or `COMMAND_FAILED` (non-zero exit).

## Limits

| Limit | Default | Contract bound | Enforced by |
|---|---|---|---|
| Wall clock | 600 s | 1–3600 s | Backend deadline, then `docker kill` |
| CPU | 1000 m | 100–8000 m | `--cpus` (cgroup `cpu.max`), capped at the Docker host's CPU count (Docker refuses more; recorded as `cpu_applied`) |
| Memory | 1024 MiB | 64–16384 MiB | `--memory` = `--memory-swap` (OOM kill) |
| Processes | 256 | 1–1024 | `--pids-limit` |
| Disk (work area) | 512 MiB | 16–20480 MiB | tmpfs size (ENOSPC) |
| Outputs | 50 MB | ≤ 512 MiB | tmpfs size, stream cap, per-output `max_bytes` |
| Logs | 1 MiB per stream | `SANDBOX_MAX_LOG_BYTES` | `head -c` in the bootstrap, marked as truncated |
| Concurrency | 4 per organization, 2 per project | settings | `sandbox_slots` |

## Observability

Boom events are written to `workflow_events` on the job's run:

- `SANDBOX_EXECUTION_REQUESTED`, `SANDBOX_INPUT_MATERIALIZED`, `SANDBOX_APPROVAL_REQUESTED`, `SANDBOX_APPROVAL_DECIDED`;
- `SANDBOX_JOB_STARTED`, `SANDBOX_JOB_FINISHED`, `SANDBOX_JOB_FAILED`;
- `SANDBOX_ARTIFACTS_COLLECTED`, `SANDBOX_WORKSPACE_CLEANED`, `SANDBOX_CLEANUP_FAILED`, `SANDBOX_RECONCILED`.

Audit records are written for workspace creation and cleanup and for approval decisions. Job rows carry durations, resource settings and the backend version (for example `docker/29.8.0+runsc`).

## Not implemented (deferred)

- Network allowlists (needs an egress proxy). Requests for them are refused.
- Preview servers and port exposure.
- Dependency caches.
- Kubernetes, Firecracker or remote runners.
- User-supplied images and image builds.
- Persistent workspaces across jobs: each job starts from the workspace revision, and writes made inside the container are discarded except declared outputs.
