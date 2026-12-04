# Assembly Sandbox security (Phase 6)

**Scope:** executing untrusted project code (imported repositories, agent-written files) in the Assembly Sandbox. Design: [assembly-sandbox.md](../architecture/assembly-sandbox.md), [ADR-015](../decisions/ADR-015-assembly-sandbox.md).

> **Honest status.**
> - The `hardened` profile (gVisor `runsc`) is the only profile accepted in production. All 9 real-runtime probes passed under gVisor `release-20261130.0` in the CI `sandbox-real` job ([evidence](../phases/PHASE_6_ASSEMBLY_SANDBOX.md#test-evidence)). That is a GitHub-hosted runner, not a production host.
> - The `standard` profile (runc) shares the host kernel. It is a development convenience, **not** a production isolation boundary.
> - No external penetration test has been done. BuildSphere has **not** been certified or independently assessed as production-grade isolation.

## Threat model

| Threat | Control | Evidence |
|---|---|---|
| Code runs in the API or worker process | Execution only through `SandboxBackend.run` inside the Boom `execute` task. `subprocess` is allowed only in `src/sandbox/docker_backend.py`, which runs only the `docker` CLI with argv and `shell=False`. No `os.system`, `popen` or `shell=True` anywhere in `src` | AST tests `test_only_the_sandbox_backend_starts_processes`, `test_no_shell_true_anywhere_in_src` |
| Unsafe fallback when isolation is missing | `verify()` before every run: the pinned runtime must be registered, runc needs seccomp, cgroup memory and pids limits must exist. Failure gives `RUNTIME_PROFILE_UNAVAILABLE` or `RUNTIME_UNAVAILABLE` and the job fails. `SANDBOX_BACKEND=disabled` by default (submissions return 503). Production refuses `fake` and non-`hardened` at startup | `test_docker_backend_refuses_a_missing_runtime_profile`, `test_unsafe_configurations_are_refused`, `test_runtime_unavailable_fails_closed`, `test_no_backend_configured_refuses_submission` |
| Host filesystem access | No bind mounts. Input is a Docker-managed volume mounted read-only. Root filesystem is read-only. Writable areas are size-limited tmpfs | Argument test; real probe: `/`, `/etc` and `/workspace/src` are not writable, and no host paths appear in `/proc/mounts` |
| Container breakout via the Docker API | The Docker socket is never mounted into any container. The `docker` CLI receives only the variables it needs to reach the daemon (`DOCKER_HOST`, `DOCKER_CONTEXT`, TLS settings, home and temp paths); none of them reach the container | Real probe: no `docker.sock`, `containerd.sock` or `podman.sock` inside |
| Privilege escalation | `--cap-drop ALL`, `no-new-privileges`, uid and gid 65534, no `--privileged`, private IPC. gVisor intercepts syscalls in the `hardened` profile | Real probe: `CapEff=0`, uid 65534 |
| Network exfiltration, SSRF, cloud metadata | `--network none` always. Allowlists are refused with `NETWORK_POLICY_UNSUPPORTED` | Real probe: only `lo`; connections to `169.254.169.254`, `1.1.1.1:53` and `host.docker.internal` fail |
| Secret leakage via the environment | Explicit `--env K=V` only, from an allowlist (`CI`, `TZ`, `LC_ALL`, `PYTHON*`, `NODE_ENV`, `PYTEST_ADDOPTS`) plus fixed `HOME`, `LANG`, `BS_*`. The host environment is never forwarded. The Docker client itself gets a minimal environment | Real probe with a host canary variable; `test_the_docker_client_gets_a_minimal_environment` |
| Command injection | The command is an argv array passed after the fixed bootstrap as `"$@"`. It is never interpolated into a shell string | `test_job_container_arguments_enforce_the_isolation_profile` (`$(rm -rf /)` stays a literal argument) |
| Resource exhaustion (fork bomb, memory, disk, CPU, time) | pids limit, memory = swap, tmpfs sizes, `--cpus`, wall-clock deadline then `docker kill` of the whole process tree, bounded result stream, concurrency slots | Real probes for each; `test_concurrency_limits_hold` |
| Malicious outputs (symlinks, devices, traversal, bombs) | The result tar goes through the Phase 5 safe archive reader with `strip_root=False`. Any unsafe entry fails the whole result. Only declared output paths are kept, within declared sizes | `test_unsafe_outputs_are_rejected`, the real symlink probe, `test_only_declared_outputs_are_collected` |
| Unbounded or hostile logs | Logs are cut to `SANDBOX_MAX_LOG_BYTES` per stream inside the sandbox and marked as truncated. They are served as `text/plain` with `nosniff` | `test_logs_are_bounded_and_retrievable` |
| Approval bypass or bait-and-switch | Approval binds `spec_sha256`. Execution recomputes the hash (`SPEC_TAMPERED`) and checks the approved hash (`APPROVAL_MISMATCH`). The workspace revision is bound (`WORKSPACE_CHANGED`). Decisions require owner or admin and must echo the hash | `test_a_modified_operation_is_not_covered_by_its_approval`, `test_approval_authority_and_binding`, `test_workspace_changes_invalidate_pending_requests`, agent tests |
| Agent misuse | Agents must hold `WORKSPACE_*` and `SANDBOX_EXECUTE` permissions. Mutating tools require a person's approval of the exact input. Tools are scoped to the execution's project and organization | `tests/sandbox/test_agent_sandbox.py` |
| Cross-tenant access | Every route checks project membership and returns 404 for other projects' ids. Workspaces must belong to the request's project. Reconciliation is filtered by project label | `test_tenant_isolation`, `test_agents_cannot_reach_another_projects_workspace` |
| Tampered input content | Blobs are re-hashed on materialization, and the revision hash is recomputed (`SNAPSHOT_INTEGRITY_FAILED`, `WORKSPACE_INTEGRITY_FAILED`) | `test_materialization_refuses_tampered_content` |
| Image supply chain | Curated images only, pinned by digest (validated at startup), `--pull never` | `test_unsafe_configurations_are_refused` |
| Crash leaves containers running | Retries reconcile prior attempts before re-running. `sandbox_reconcile@1` removes labelled orphans and fails `LOST` jobs. Cleanup is verified | `test_a_crashed_attempt_is_reconciled_before_running_again`, `test_reconcile_removes_orphans_and_fails_lost_jobs` |
| Stale worker writes | Fenced writes (run lock plus fencing token), so a worker whose lease was taken over cannot record results | `test_a_stale_worker_cannot_record_results` |

## Residual risks and requirements

- **The Docker daemon is root-equivalent.** The worker host that runs the Docker backend must be dedicated to sandbox work. Never give the API, or a shared machine, Docker access.
- **The `standard` profile shares the host kernel.** A kernel vulnerability can escape a runc container. Use it only on developer machines.
- **gVisor reduces kernel attack surface but is not a guarantee.** Keep `runsc` and the host patched.
- **`--init`** makes Docker place its own `docker-init` (tini) binary read-only in the container, running as uid 65534. It is a Docker-supplied file, not host or project data.
- **tmpfs counts against memory.** Large `disk_mib` values consume host RAM; the contract bounds them.
- **Outputs are untrusted.** Consumers (future phases, people downloading artifacts) must treat them as untrusted data.
- **Not implemented:** egress proxy and allowlists, image scanning, per-job seccomp or AppArmor profiles beyond the runtime defaults, user namespaces remapping (`userns-remap`), and rate limiting of submissions beyond concurrency slots.
