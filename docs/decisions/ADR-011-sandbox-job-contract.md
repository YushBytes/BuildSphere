# ADR-011: Define the sandbox job contract now and execute nothing

- **Status:** Accepted (2026-12-03)
- **Context:** Later phases (Assembly Sandbox, Quality Guardian) will build and test generated code. The product owner chose a **self-hosted sandbox** as the target and ruled out executing untrusted code in the API or worker processes. Phase 3 must prepare without running anything.

## Decision

- **`SandboxJobSpec` v1** (`src/boom/sandbox_contract.py`) is the request a future runner will accept. Pydantic validation rejects unsafe specs at the boundary:
  - **Identity:** organization, project, run, task and job are UUIDs set by Boom from trusted state, never from job input.
  - **Image:** pinned by digest (`…@sha256:<64 hex>`), so mutable tags are rejected.
  - **Inputs:** referenced as artifacts by id and SHA-256, so the runner verifies hashes before use. Mount paths are relative, with no empty, `.` or `..` segments.
  - **Outputs:** declared with a per-output byte limit that must fit the total output limit, and registered as artifacts afterwards.
  - **Limits:** mandatory, with no unlimited values: wall clock, CPU, memory, process count, disk and output bytes.
  - **Network:** `none` by default. `allowlist` requires explicit `host:port` entries.
  - **Security profile:** fixed and cannot be weakened. The root filesystem is read-only, the process runs as non-root, privilege escalation is off, all capabilities are dropped, and there are no host mounts.
  - **Secrets:** only named `secret_refs`. Secret-like environment variable names (`*KEY*`, `*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*CREDENTIAL*`) are rejected.
- **Nothing imports or executes the contract** in Phase 3. A test fails if any `src` module imports it, or imports `subprocess` or `docker`.

## Consequences

- The runner (later phase) is designed against a fixed interface and must pass its own security review before any execution is enabled.
- Contract changes are versioned like the Intelligence contract: minor versions add optional fields, and major versions break.
