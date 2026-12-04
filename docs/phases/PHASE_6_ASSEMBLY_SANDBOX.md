# Phase 6: Assembly Sandbox (completed, with deferred items)

**Goal:** execute builds, tests and commands on project code in an isolated, resource-limited, network-denied environment. Execution is driven by Boom, approved per exact operation, and its outputs are recorded as verified artifacts.

Decision: [ADR-015](../decisions/ADR-015-assembly-sandbox.md). Design: [`assembly-sandbox.md`](../architecture/assembly-sandbox.md). API: [`assembly-sandbox-api.md`](../api/assembly-sandbox-api.md). Security: [`ASSEMBLY_SANDBOX_SECURITY.md`](../security/ASSEMBLY_SANDBOX_SECURITY.md).

## Starting point (verified)

`main` at `1f09d51` (Phase 5), CI green. Reused, not duplicated:

- the sandbox job contract (ADR-011), evolved additively to version 1.1;
- the Boom engine (gates, leases and heartbeats, fencing, retries, cancellation, resume, events);
- Phase 4 operation-bound agent approvals, the tool registry and central permissions;
- Phase 5 snapshots, the content-addressed blob store and the safe archive reader;
- the artifact registry.

## Delivered

| Area | Deliverable |
|---|---|
| Contract | `SandboxJobSpec` 1.1 (`workspace`, `runtime_profile`, `purpose`, ...). Version 1.0 documents still validate |
| Configuration | `SANDBOX_*` settings. Disabled by default. Production refuses `fake` and non-`hardened`. Images must be digest-pinned |
| Runtime | `SandboxBackend` protocol; `DockerBackend` (`hardened` = gVisor runsc, `standard` = runc plus hardening); deterministic `FakeBackend` |
| Workspaces | Copies of snapshots with revision hashes, safe paths, limits, TTL and integrity-verified materialization |
| Lifecycle | 11 job states with enforced transitions; `sandbox_execution@1` (prepare, approval gate, execute, collect, cleanup) and `sandbox_reconcile@1` |
| Approvals | Policy (initial execution, shells, installs, non-template commands); spec-hash binding; tamper and revision checks; agent approvals carried over |
| Limits | Wall clock, CPU, memory = swap, pids, tmpfs disk and output sizes, bounded logs, concurrency slots per organization and project |
| Results | Safe archive parsing; declared outputs only; logs and outputs as hashed artifacts with provenance |
| Recovery | Reconcile-before-retry; orphan removal; `LOST` jobs; slot release; workspace expiry |
| API | 11 tenant-scoped routes under `/v1/projects/{id}/sandbox` |
| Agents | `workspace.list`, `workspace.read`, `workspace.write`, `sandbox.execute`, `sandbox.inspect`; permissions `workspace.read`, `workspace.write`, `sandbox.execute` |
| Data | Migration `a8b9c0d1e2f3`: 4 tables, additive |
| Operations | Fake-runtime compose smoke (`scripts/compose_sandbox_smoke.py`); CI job `sandbox-real` installs gVisor and runs the real probes with the hardened profile |

## Acceptance checklist

| Requirement | Status | Evidence |
|---|---|---|
| Versioned, additive contract | ✅ | `tests/boom/test_sandbox_contract.py`; `test_v11_spec_is_valid_and_v10_documents_still_validate` |
| One real isolated backend plus a fake | ✅ | `DockerBackend`, `FakeBackend` |
| Fails closed; no unrestricted fallback; fake refused in production | ✅ | `test_unsafe_configurations_are_refused`, `test_docker_backend_refuses_a_missing_runtime_profile`, `test_runtime_unavailable_fails_closed`, `test_no_backend_configured_refuses_submission` |
| Workspaces from snapshots | ✅ | `test_workspaces_copy_snapshots_and_track_revisions`, `test_materialization_refuses_tampered_content` |
| Filesystem isolation | ✅ | Argument test; real `test_isolation_probe` (read-only root and src, no host mounts, no Docker socket) |
| Network denied by default | ✅ | Real probe (only `lo`; metadata, internet and host DNS unreachable); allowlist refused |
| Runtime-enforced limits | ✅ | Real `test_pids_limit`, `test_memory_limit`, `test_disk_and_output_quotas`, `test_deadline_kills_the_whole_process_tree`; CPU quota in the isolation probe |
| Lifecycle states | ✅ | `src/sandbox/models.py`; workflow tests |
| Cleanup and orphan reconciliation | ✅ | `test_a_crashed_attempt_is_reconciled_before_running_again`, `test_reconcile_removes_orphans_and_fails_lost_jobs`; every real test asserts zero leftover resources |
| Artifacts with hashing | ✅ | `test_execution_artifacts_record_provenance`; hash-verified download in the end-to-end and compose tests |
| Agent tools, permissions, operation-bound approvals | ✅ | `tests/sandbox/test_agent_sandbox.py` |
| Boom handlers | ✅ | prepare, approval, execute (monitoring and cancellation inside), collect, cleanup, reconcile |
| Migrations on PostgreSQL and SQLite | ✅ | Round trip with `alembic check` showing no drift on both |
| Tenant-scoped APIs | ✅ | `test_tenant_isolation` |
| Observability events | ✅ | 11 `SANDBOX_*` event types; asserted in the happy-path test |
| Compose fake-runtime integration | ✅ | Passes locally; CI `docker` job |
| Real hardened-runtime (gVisor) verification | See the CI evidence below | CI `sandbox-real` job |

## Test evidence (local, before push)

| Check | Result |
|---|---|
| Full suite, SQLite | 694 passed, 10 skipped (the 8 real-runtime probes are opt-in) |
| Full suite, PostgreSQL 16 (disposable container) | 694 passed, 10 skipped |
| Alembic `upgrade head` → `check` → `downgrade f7a8b9c0d1e2` → `upgrade head` | SQLite and PostgreSQL: clean, no drift |
| Real-runtime probes, **standard** profile (runc) | 8 passed. Docker Desktop 29.8.0, WSL2 kernel 6.18, cgroup v2 |
| Compose smoke (agents, project intelligence, sandbox) | All three PASS on PostgreSQL with the worker process |
| ruff baseline, strict, format; mypy | Clean |

The **hardened** profile could not be verified locally because gVisor is not installed on the development host. The CI `sandbox-real` job installs `runsc` and runs the same probes with `BUILDSPHERE_SANDBOX_PROFILE=hardened`. That run's result is the only evidence for the hardened profile and is recorded in the delivery report.

## Deferred (not implemented)

- Network allowlists and an egress proxy (`NETWORK_POLICY_UNSUPPORTED`); dependency installation from registries therefore cannot fetch packages.
- Preview servers and port exposure.
- Dependency caches.
- Persisting in-container changes back to the workspace (only declared outputs survive).
- Kubernetes, Firecracker and remote runners.
- User-supplied images and image builds; image scanning.
- `userns-remap`; custom seccomp and AppArmor profiles.
- Production deployment of a dedicated sandbox worker host.
- External security assessment.
