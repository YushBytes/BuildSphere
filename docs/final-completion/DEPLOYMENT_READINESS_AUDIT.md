# Deployment readiness audit

**Verdict: not ready for authorized production deployment yet. No deployment was attempted.**

## What is prepared

- Backend Docker image is based on a digest-pinned Python image, runs as a non-root user, has `/health/live` healthcheck, and contains the API, migrations and worker code.
- `docker-compose.yml` is a local-development stack: PostgreSQL, migration one-shot, API and worker. It uses development identity defaults and is not a production deployment manifest.
- CI builds the backend image, validates Compose, runs six deterministic Compose system smokes and a live browser test against a disposable Compose API/database/worker.
- `scripts/check_production_config.py` validates a production environment before process startup; PostgreSQL, OIDC and conservative policies are required.
- Backup/restore is implemented and the CI operator round trip restores and verifies a disposable PostgreSQL database and artifacts.
- `web/next.config.ts` enables Next standalone output, but there is no `web/Dockerfile` and no production Compose/reverse proxy configuration in the audited revision.

## Missing environment-specific evidence

| Prerequisite | Why it blocks deployment |
|---|---|
| OIDC provider registration and successful login | Real-user authentication cannot be asserted from local token tests. |
| HTTPS Vault service and scoped token | Secret-using operations fail closed; no secret resolution has been exercised against Vault. |
| PostgreSQL service with backups/PITR and artifact volume strategy | CI restore is disposable evidence; there is no scheduled off-host backup or approved RPO/RTO. |
| Dedicated worker host with Docker and gVisor `runsc` | CI verifies runsc, but no deployment worker host or safe daemon boundary exists. |
| Live repository provider setup (only if repository writes are enabled) | GitHub App is contract-tested but has no App/installation/canary write. |
| Live deployment adapter and target (only if live deploy is required) | No live deployment provider implementation exists. |
| TLS/reverse proxy, network segmentation, log/metrics, retention and alerting | These require target infrastructure and trusted-proxy configuration. |
| Independent security/sandbox review | Required before exposing execution of untrusted project code to real tenants. |
| Python dependency lock and immutable Actions pinning | Reproducible supply-chain hardening remains incomplete. |

## Configuration findings

The existing production preflight checks settings but does not create infrastructure, provision secrets, run an external authentication test, or certify deployment safety. The Compose development file mounts no Docker socket and uses a fake/disabled sandbox unless separately configured. Do not turn it into production by changing `ENVIRONMENT` alone. An operator must select and document a deployment topology, then validate that the worker alone reaches its hardened Docker/runsc runtime.

Exact pre-deployment tasks and a future (not executed) procedure are in `PRE_DEPLOYMENT_CHECKLIST.md` and `DEPLOYMENT_RUNBOOK.md`.
