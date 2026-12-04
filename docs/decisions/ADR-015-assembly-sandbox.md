# ADR-015: Assembly Sandbox: workspaces from snapshots, isolated containers driven by Boom

- **Status:** Accepted (2026-12-04). Supersedes the "execute nothing" part of ADR-011. The contract stays, now at version 1.1.
- **Context:** Phase 6 must let BuildSphere build, test and run software. Several constraints apply:
  - inputs are untrusted repository content (ADR-014) plus agent-written files;
  - there is no verified authentication (ADR-012) and no credentials vault;
  - the API and ordinary worker processes must never execute user code;
  - one development host (Docker Desktop, runc only) differs from production-grade hosts (gVisor available).

## Decision

- **Workspaces are mutable copies of immutable snapshots.**
  - `sandbox_workspaces` and `sandbox_workspace_files` reference the Phase 5 content-addressed blob store; the snapshot is never modified.
  - Every write or delete bumps a `revision` and recomputes `revision_sha256` (the canonical hash of the path/hash/size manifest).
  - Paths go through the Phase 5 `safe_path` rules. There are per-write, file-count and total-size limits, and a TTL.
- **Executions bind to an exact operation.**
  - A request becomes a `SandboxJobSpec` version 1.1 (workspace id plus revision hash, digest-pinned image, argv, limits, outputs, `network: none`, runtime profile, purpose). Its canonical hash is `spec_sha256`.
  - Approvals record that hash. Execution recomputes it and refuses `SPEC_TAMPERED` or `APPROVAL_MISMATCH`.
  - A workspace changed after submission fails with `WORKSPACE_CHANGED`.
- **Approval policy.** Approval is required for:
  - a workspace's first execution;
  - any shell (`sh`, `bash`, `env`, ...);
  - dependency installation;
  - any argv outside the curated templates.

  Owners and admins decide. An agent's `sandbox.execute` tool approval (Phase 4 operation-bound approvals) counts as the job approval because it bound the same input.
- **Execution happens only in Boom.**
  - `sandbox_execution@1` runs `prepare → approval (gate) → execute → collect → cleanup`.
  - The execute task holds its lease with heartbeats while the backend runs, and is bounded by the wall-clock deadline.
  - Fencing applies to every write. Retries first reconcile (kill and remove) any container a previous attempt left.
  - Concurrency is enforced by unique `(scope, slot)` rows per organization and project. Slot exhaustion is a retryable `CONCURRENCY_LIMIT`.
- **One real backend: Docker Engine CLI.**
  - It runs on the worker host only, through argv `subprocess` calls (no shell) with a minimal client environment.
  - **Profiles:**
    - `hardened`: gVisor `runsc`, required in production;
    - `standard`: runc plus hardening, development only.
  - **Every job container** runs with:
    - `--network none`, `--read-only`, `--cap-drop ALL`, `no-new-privileges`, uid 65534, private IPC;
    - pids, memory (= swap) and CPU limits, `--pull never`, `--log-driver none`, explicit `--env` only;
    - input in a Docker-managed volume mounted read-only;
    - writable areas as size-limited tmpfs.

    Nothing from the host is bind-mounted, and the Docker socket is never exposed.
  - A fixed bootstrap script runs the user's argv as `"$@"`, bounds logs, and streams a tar of results to stdout.
  - `verify()` fails closed when the runtime, seccomp or cgroup limits are missing. No fallback to unrestricted Docker exists.
- **A deterministic fake backend.** It never starts a process and serves tests and the compose smoke test. Configuration refuses it in production.
- **Results are untrusted data.**
  - The result tar goes through the Phase 5 safe archive reader: links, devices, traversal and bombs are rejected and the whole result is failed.
  - Only declared output paths are kept, within declared sizes.
  - Logs are bounded and marked as truncated.
  - Everything is stored through the artifact registry with hashes and provenance (job, spec hash, workspace revision, image).
- **Reconciliation** (`sandbox_reconcile@1`, per project or global) removes labelled runtime resources no live job owns, fails jobs whose task is gone (`LOST`), frees slots and expires workspaces.
- **Agents** get `workspace.list`, `workspace.read`, `sandbox.inspect` (read) and `workspace.write`, `sandbox.execute` (mutating, approval required) through new mediated permissions. `EXECUTE_COMMANDS` and `MODIFY_PROJECT_FILES` (direct host access) remain unavailable.

## Consequences

- Real execution exists, but its strength depends on the profile. `standard` shares the host kernel. Only `hardened` (gVisor) is acceptable in production, and that is enforced at startup.
- Network-dependent work (dependency installation from registries, previews) cannot run yet. Allowlisted egress needs a proxy and is deferred. Requests for it are refused.
- Docker CLI coupling: Kubernetes, Firecracker and remote runners are deferred behind the `SandboxBackend` protocol.
- The worker host needs the Docker daemon. Giving a worker Docker access is root-equivalent on that host, so it must be a dedicated machine. The API never gets it.
