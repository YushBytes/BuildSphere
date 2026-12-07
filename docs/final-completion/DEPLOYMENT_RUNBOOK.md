# Future deployment runbook

This runbook describes a future controlled rollout. **It was not executed in this task. Do not run it against production until the prerequisites and a separate deployment authorization are complete.**

## Target topology

Browser → managed TLS/reverse proxy → Next.js web service → private FastAPI API → PostgreSQL and Boom workers. The sandbox-capable worker runs on a dedicated gVisor host. Vault, OIDC, metrics, artifact storage and backup service are separate protected dependencies. Only web ingress is public. Do not expose the API key, API, database, Vault, Docker daemon or `/metrics` publicly.

The repository currently has a backend Dockerfile and development `docker-compose.yml`, but no frontend Dockerfile or production Compose manifest. Do not treat the local Compose file as a production topology. Choose whether web/API/worker are deployed using a platform's service definitions, Kubernetes, or an approved Compose host; document network and secret injection for the chosen target before release.

## Required inputs

Provisioned DNS/TLS, OIDC registration, PostgreSQL 16, Vault, artifact volume and backups, dedicated worker runtime, log/metrics sinks, container registry and operator access. Populate only through the deployment secret manager. Required names are enumerated by `.env.example`, `src/config.py`, and `scripts/check_production_config.py`: `API_KEY`, `DATABASE_URL`, `AUTH_MODE`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_REDIRECT_URI`, `CORS_ALLOWED_ORIGINS`, `SECRET_PROVIDER`, `VAULT_ADDR`, `VAULT_TOKEN`, `WORKSPACE_ROOT`, sandbox settings and `LLM_BUDGET_POLICY`; the GitHub App and metrics variables are conditional.

Never put production values in `.env`, command-line arguments, CI logs, image build args, source control or the browser. Ensure the web proxy uses an internal API URL and only server-side `BUILDSPHERE_API_KEY`.

## Pre-release procedure (future, controlled environment)

1. Select a release commit and verify required CI checks, dependency scans and image digest provenance. Build API and web artifacts in CI; do not build with secrets in the context.
2. Provision the target services and secret manager. Set up private networking, TLS, health checks, rate limits, persistent artifacts and off-host backup schedule.
3. Run `scripts/check_production_config.py` in the same injected environment as the API/worker. It must exit 0 and must not log secret values. Separately check application readiness and external OIDC/Vault evidence.
4. Take and verify a backup. Run Alembic upgrade as a one-shot release task against a disposable/staging database first. Confirm compatibility and rollback strategy before any production migration.
5. Start API instances, then workers on the approved runtime. Keep sandbox execution disabled until runsc/host checks pass. Start web service and route external TLS traffic only to it.
6. Verify `/health/live`, `/health/ready`, OIDC login/logout, workspace isolation, metrics authentication, worker heartbeats, secret-provider canary, backup marker and a disposable end-to-end lifecycle. No live production deployment is part of this runbook's acceptance.
7. Observe error rates, queue depth, provider denials and readiness. Record release commit, image digests, migration revision, backup id and approver.

## Rollback

- Stop routing new traffic at the reverse proxy and stop new workers before changing application versions.
- Do not downgrade or reverse a production migration without a reviewed data-preserving plan. Prefer a forward fix when schema changes are additive; restore into a new empty database when disaster recovery requires it.
- Restore artifacts from a verified backup and verify hashes. Reconcile in-flight workflow/domain runs and settle usage reservations using the documented operator tools.
- Revoke compromised sessions and rotate service/API/provider/Vault credentials through their owners. Check audit records and readiness before resuming.
- Record incident, data-loss window, migration revision, checksums and follow-up tests.

See `docs/operations/BACKUP_AND_DISASTER_RECOVERY.md` and `docs/operations/OBSERVABILITY_AND_RUNBOOKS.md` for the detailed operator procedures. This runbook is not evidence of a production rehearsal.
