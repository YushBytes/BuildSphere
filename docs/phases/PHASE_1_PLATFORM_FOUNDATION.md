# Phase 1: Platform Foundation, Security Hardening and initial Boom integration (completed, with deferred items)

**Integrated into `main`** on 2026-12-03 by fast-forward `ba22216..16c797e` (PRs #1 and #2, recorded as merged). The historical branches `phase-1-platform-foundation`, `phase-1-boom-integration` and `phase-2-boom-engine` are preserved.

## Delivered

- **Platform:**
  - SQLAlchemy 2 models with Alembic migrations: users, organizations, memberships, projects, plugin registry, project plugins, credentials (schema only), jobs, audit log;
  - layered API (`/platform/...`);
  - organization/project authorization with admin-role enforcement.
- **Boom Engine:**
  - durable runs, stages and events, with a CAS-claimed database queue and workers;
  - leases with heartbeat and fencing; retries bounded even across worker crashes;
  - idempotent creation; cancellation (immediate during backoff);
  - resumable SSE; per-run output directories.
  - Design: [`../architecture/boom-engine.md`](../architecture/boom-engine.md).
- **Security hardening:**
  - generator and self-healer path containment;
  - LLM error-leakage fix;
  - fail-closed identity stub;
  - honest `/health`;
  - test suite isolated from real databases and keys.
- **Correctness fixes found by verification:**
  - enum persistence on migrated PostgreSQL (platform and Boom);
  - `boom_events.updated_at` drift (migration `5b8e1d2f9a40`).
- **CI:** Alembic round trip and the suite on PostgreSQL 16 and SQLite.

## Evidence at integration (`16c797e`)

| Check | Result |
|---|---|
| Suite, SQLite | 298 passed, 2 skipped (the Postgres-only tests) |
| Suite, PostgreSQL 16 | 302 passed |
| Alembic | upgrade → check (no drift) → downgrade → upgrade, on PostgreSQL and SQLite |
| Docker image | built and served the platform API against a migrated PostgreSQL database |

## Deferred (still open)

1. Real end-user authentication (replace the `X-User-Id` stub).
2. Member invitation and role management endpoints.
3. Credentials vault, plus the nullable-unique constraint fix on `platform_credentials`.
4. Rate and request-size limits on the original AI and platform endpoints.
5. Restricting the generic `POST /platform/projects/{id}/jobs`.

These are tracked in [`../roadmap/PHASE_STATUS.md`](../roadmap/PHASE_STATUS.md). Items 1–3 are prerequisites for exposing BuildSphere to real users and for Project Intelligence and Delivery.
