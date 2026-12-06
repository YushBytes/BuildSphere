# ADR-022: Production topology and trust boundaries

- Status: Accepted (Phase 12). Documented; not deployed by this project.

## Topology

```
Browser ──HTTPS──> Next.js web server (session cookie, API key; the only browser-facing component)
                      │  X-API-Key + Bearer session
                      ▼
               API instances (stateless; FastAPI/uvicorn; non-root container; /health/live, /health/ready, /metrics)
                      │
   ┌──────────────────┼────────────────────────────┬─────────────────────────┐
   ▼                  ▼                            ▼                         ▼
PostgreSQL 16     Artifact volume (WORKSPACE_ROOT)   Secret store (Vault KV v2)   OIDC provider
(state, rate      content-addressed, hashed          values only                 identities only
 limits, audit)          ▲
                         │
               Boom workers (stateless; heartbeats; housekeeping)
                         │  docker CLI (no socket in API containers)
                         ▼
               Dedicated sandbox host: Docker + gVisor runsc (hardened profile), no network for jobs
```

## Trust boundaries

1. **Browser and web server.** Cookies are httpOnly; no tokens reach page code; the proxy is allow-listed and marks
   responses inert.
2. **Web server and API.** Service API key plus a per-user session; the API decides every authorization.
3. **API or worker and sandbox.** Workloads run under gVisor with no network, no host mounts, no Docker socket,
   digest-pinned images, enforced limits and orphan reconciliation. Production never falls back to runc (startup
   refuses `SANDBOX_ISOLATION=standard`).
4. **BuildSphere and the secret store.** Values are fetched at the moment of use and never persisted.

## Requirements

- API and workers: two or more API instances behind a load balancer; workers sized by queue depth
  (`buildsphere_queue_depth`); database connection pool kept below the PostgreSQL `max_connections` budget per
  instance.
- PostgreSQL with PITR-capable backups (see BACKUP_AND_DISASTER_RECOVERY.md); off-host copies of the artifact volume.
- Configuration validated at startup (`production_problems`); preflight with `scripts/check_production_config.py`.
