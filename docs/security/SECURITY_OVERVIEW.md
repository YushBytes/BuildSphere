# Security overview

BuildSphere is **not production-ready**. This page lists the controls that exist and the limitations that remain.

## Controls in place

| Area | Control | Evidence |
|---|---|---|
| Service access | `X-API-Key` on every non-public endpoint; constant-time comparison; 503 if unset | `src/auth.py`, API tests |
| Tenant isolation | Organization membership checked for every project-scoped route (platform, Boom, Intelligence) | Cross-organization tests return 403 with no content |
| Roles | `owner`/`admin` required for project update, archive and plugin changes | `tests/platform/test_authorization_hardening.py` |
| Identity stub fail-closed | `X-User-Id` refused (503) in production unless `ALLOW_DEV_IDENTITY_HEADER=true` | Same tests; verified in the Docker image |
| Filesystem | Every generated or healed file write goes through `src/security.py` containment (Windows and POSIX traversal, drive/UNC, NTFS streams, reserved names, symlinks/junctions refused) | `tests/test_generator_containment.py` (filesystem-level, includes real junction escapes) |
| LLM output | Treated as data only; validated against strict contracts; never executed; never echoed in errors | `tests/intelligence/test_engine.py`, `test_api.py`, `tests/test_llm_error_leakage.py` |
| Prompt injection | User content in data blocks the model is told not to obey; closing tags neutralized | `tests/intelligence/test_deterministic_modules.py` |
| Provider errors | Normalized; messages contain status codes only; no keys or bodies | `tests/test_llm_providers.py` |
| Secrets | `.env` git-ignored (never committed in any revision); keys only from the environment; CI uses a fake key | History scan; `.gitignore` |
| Resource limits | Input size limits; Intelligence generation budget per project per hour; LLM timeouts and bounded retries | Contract and service tests |
| Audit | Platform, Boom and Intelligence mutations write audit records (forbidden-key guard on metadata) | Service tests |
| Test safety | Test suite never inherits a real `DATABASE_URL`, LLM key or workspace | `tests/conftest.py` |
| Dependencies | `pip-audit` in CI over pinned runtime and dev dependencies (clean at last check) | CI `quality` job |

## Known limitations

1. **No real end-user authentication.** `X-User-Id` is a development stub. Anyone with the API key can act as any user wherever the stub is enabled. A decision is needed (OAuth/OIDC vs. first-party sessions/JWT).
2. **No secrets vault.** `platform_credentials` is schema only. Its unique constraint includes nullable `project_id`, and PostgreSQL accepts duplicate org-wide rows (verified). It is unused today.
3. **No member-management endpoints.** Memberships can't be granted or revoked through the API.
4. **Rate limiting** exists only for Intelligence generations (per project). The original AI endpoints and the platform API have no rate limits or request-size limits.
5. **Prompt injection** is mitigated, not solved. Model output could still contain misleading content. It is validated for structure, not truth, and is labeled with its origin.
6. **TOCTOU in containment.** A symlink swapped in concurrently between check and write is not fully prevented. Generated code is never executed by BuildSphere.
7. **Generic jobs endpoint.** `POST /platform/projects/{id}/jobs` accepts any job type and input, and nothing processes those jobs.
8. **CORS** uses a configured allowlist with credentials; there is no CSRF protection, because no browser session authentication exists.

## Reporting

This is a private repository. Report vulnerabilities to the repository owner directly rather than in public issues.
