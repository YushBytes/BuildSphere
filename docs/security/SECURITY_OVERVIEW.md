# Security overview

BuildSphere is **not production-ready**. This page lists the controls that exist and the limitations that remain. _Updated for Phase 12 (2026-12-07)._

## Controls in place

| Area | Control | Evidence |
|---|---|---|
| Service access | `X-API-Key` on every non-public endpoint; constant-time comparison; 503 if unset | `src/auth.py`, API tests |
| Identity boundary | Provider-neutral `IdentityResolver`: `dev_header` for unverified development identity; OIDC for verified ID-token/session authentication. Production refuses the development header with no override; unknown modes fail at startup. A missing identity returns 401 | `src/platform/identity.py`, `src/platform/auth/oidc.py`, `tests/security/test_oidc_authentication.py`, ADR-019 |
| Tenant isolation | Organization membership is checked on every project-scoped route: platform, Intelligence, runs, brief and planning runs, usage, artifacts. Other organizations get 403 with no content; foreign run, task or artifact ids get 404 | Cross-organization tests in `tests/boom`, `tests/intelligence`, `tests/usage`, `tests/artifacts` |
| Roles | Owner or admin is required for project settings, specification decisions, brief-run approval and budget changes | `test_authorization_hardening.py`, `tests/intelligence/test_api.py`, `tests/usage/test_ledger.py` |
| Approval integrity | Approvals are bound to a snapshot's id and SHA-256 (`bs-json-c14n/1`). Boom re-verifies hash, contract, readiness, approval and currency when a planning run is created and again when it executes. The workflow gate never approves by itself | ADR-009, `tests/intelligence/test_readiness_and_intake.py`, `tests/workflows` |
| LLM spend | Every provider attempt (retries and failures included) is reserved, then settled, in a ledger. Budget rows are locked atomically. Production refuses to run without enforcement, and any reservation error fails closed. An AST test blocks unmetered provider access | ADR-008, `tests/usage` |
| Off-process generation | LLM work runs in Boom workers, not the API process. Runs are cancellable, deadline-bound and fenced | ADR-007, `tests/boom`, `tests/workflows` |
| Workspaces and files | Paths are built only from validated lowercase UUIDs (`orgs/<org>/projects/<project>/…`). Writes are atomic (O_EXCL temp file plus `os.replace`) and refuse symlinked or hard-linked targets. Containment checks reject traversal, drive and UNC paths, NTFS streams and reserved names | `src/platform/workspace.py`, `src/security.py`, `tests/test_path_containment.py` |
| Artifact integrity | Content-addressed blobs; SHA-256 and size are re-verified on every read, and a mismatch returns 409. Served as an attachment with `nosniff`. No content is stored in the database; size and metadata are bounded | `src/platform/artifacts`, `tests/artifacts` |
| Request limits | Global body limit (`MAX_REQUEST_BYTES`, default 1 MiB) for declared and streamed bodies (413). Contract-level field limits. Paginated lists (≤ 200) | `src/platform/api/limits.py`, `tests/test_api_service.py` |
| LLM output | Treated as data only. Validated against strict contracts, never executed, and never echoed in errors, task results or events | Intelligence and workflow tests (`MARKER` checks) |
| Prompt injection | User content goes in data blocks the model is told not to obey; closing tags are neutralized | `tests/intelligence/test_deterministic_modules.py` |
| Provenance | `explicit` claims need a verbatim user quote; unsupported ones are relabeled `inferred`. This is lexical evidence, not proof | `src/intelligence/provenance.py`, ADR-009 |
| Provider errors | Normalized to stable codes. Messages carry status only, never keys or bodies | `tests/test_llm_providers.py`, workflow tests |
| Events | Payloads are scrubbed of secret-like keys and capped at 4 KB | `tests/boom/test_engine.py` |
| Project Intelligence (Phase 5) | Imported repositories are parsed, never executed; GitHub host/redirect allowlist; archive bomb, traversal and link protection; secret redaction; tenant-scoped snapshots; details in [`PROJECT_INTELLIGENCE_SECURITY.md`](PROJECT_INTELLIGENCE_SECURITY.md) | `tests/project_intel` |
| Agent Runtime (Phase 4) | Centralized tool policy, operation-bound approvals, fenced writes, metered and bounded execution; details in [`AGENT_RUNTIME_SECURITY.md`](AGENT_RUNTIME_SECURITY.md) | `tests/agents` |
| Code execution (Phase 6) | Only inside the Assembly Sandbox, from Boom tasks: isolated containers (gVisor `hardened` required in production), no network, read-only root, no capabilities, non-root, enforced limits, per-operation approval, safe output collection, fail-closed runtime checks. `subprocess` is allowed only in `src/sandbox/docker_backend.py`; no `shell=True` anywhere. Not independently assessed; details in [`ASSEMBLY_SANDBOX_SECURITY.md`](ASSEMBLY_SANDBOX_SECURITY.md) | ADR-015, `tests/sandbox`, `tests/boom/test_sandbox_contract.py` |
| Secrets | `.env` is git-ignored and has never been committed in any revision. Keys come only from the environment; CI uses a fake key | History scan, `.gitignore` |
| Audit | Platform, Intelligence (including decisions) and budget mutations write audit records, with a forbidden-key guard on metadata | Service tests |
| Test safety | The test suite never inherits a real `DATABASE_URL`, LLM key or workspace | `tests/conftest.py` |
| Verification (Phase 7) | Quality Guardian runs project code only as Assembly Sandbox jobs approved per plan hash; static checks never execute code; secrets are redacted everywhere; vulnerability data only from an offline advisory bundle; the gate never passes without evidence; waivers need an owner/admin, a reason and an audit record; the Quality Analyst agent is read-only and cannot change gates. Details in [`QUALITY_GUARDIAN_SECURITY.md`](QUALITY_GUARDIAN_SECURITY.md) | ADR-016, `tests/quality` |
| Repair (Phase 8) | Recovery Engine repairs only through structured, hash-bound patches approved by an owner/admin for the exact proposal hash; PROHIBITED changes (weakened tests, suppressions, removed auth/audit, disabled security controls, secrets) are never approvable; HIGH risk needs an explicit acknowledgement; patches apply only in the Assembly Sandbox; Quality Guardian alone decides VERIFIED; rollback preserves history; agents are read-only and metered. Details in [`RECOVERY_ENGINE_SECURITY.md`](RECOVERY_ENGINE_SECURITY.md) | ADR-017, `tests/recovery` |
| Delivery (Phase 9) | Only revisions with a Quality Guardian gate PASS on the exact revision (and a VERIFIED recovery case for repairs) are deliverable; gate waivers need policy, an owner/admin, a reason and two audit records; change sets are hash-bound, conflict-checked and secret-scanned; commits are verified object by object and pushed to dedicated branches, never forced, never to the default branch without policy; builds only in the Assembly Sandbox with re-verified artifacts and provenance; production deployments need an approved release and an explicit admin approval of the exact plan; credentials and secrets are references resolved at use, failing closed without a provider (no vault selected); health checks are SSRF-guarded; fake providers are dev/test only and labelled. Details in [`DELIVERY_PLATFORM_SECURITY.md`](DELIVERY_PLATFORM_SECURITY.md) | ADR-018, `tests/delivery` |
| Dependencies | `pip-audit` runs in CI | CI `quality` job |

## Known limitations

1. **No identity provider configured yet.** Phase 12 implemented OIDC authentication with verified ID tokens and server-side sessions (ADR-019), and production refuses the `dev_header` stub at startup. Until an operator registers BuildSphere with a provider and verifies a login, production user authentication is not operationally ready.
2. **No secret store configured yet.** Phase 12 added a secret-store contract with a Vault KV v2 adapter and managed secrets (ADR-020); without a configured store secret operations fail closed. The legacy `platform_credentials` table is still unused schema.
3. **No member-management endpoints.**
4. **Rate limiting** is enforced per IP, authentication route, user, write and organization (Phase 12). On SQLite its tail latency is high; production requires PostgreSQL.
5. **Cancel and resume** need the member who started the work or an owner/admin (Phase 12).
6. **Orphaned reservations** are settled at their reserved size by worker housekeeping (Phase 12). Per-task and per-run token caps are best-effort under `unrestricted`.
7. **Prompt injection** is mitigated, not solved. Output is validated for structure, not truth.
8. **TOCTOU in the filesystem.** A process that can modify the workspace concurrently could race the link checks. Nothing BuildSphere writes is executed.
9. **CORS** uses an allowlist. Browser sessions live on the web server (httpOnly, SameSite=Lax cookies); the API itself takes Bearer sessions only from the web server, so it has no cookie-based CSRF surface. OIDC logins are bound to the browser that started them.

## Phase 3 security review (2026-12-03)

The review covered every Phase 3 route for authorization (members vs. owner/admin, cross-tenant 403/404), idempotency and conflict handling, reservation atomicity, fencing of stale workers, event and task error content, path construction and dangerous calls (`subprocess`, `eval`, `pickle`, `yaml.load`: none in `src`).

- **Found and fixed:** budget reservation loaded all tenants' budgets and filtered in Python. It now queries only the caller's organization and applicable scopes, with a regression test (`df6d6b6`).
- **Accepted and documented:** limitations 5 and 6 above.

## Reporting

This is a private repository. Report vulnerabilities to the repository owner directly rather than in public issues.
