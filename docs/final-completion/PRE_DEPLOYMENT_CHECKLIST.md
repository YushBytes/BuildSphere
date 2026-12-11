# Pre-deployment checklist

BuildSphere V3 additionally requires the [mandatory external authentication release checklist](../buildsphere-v3/PRE_PRODUCTION_RELEASE_CHECKLIST.md). Phase 3 conditional local-development acceptance does not authorize pre-production or production deployment.

**Do not deploy until every applicable critical item is checked by the service owner.** This checklist prepares a future deployment; it records no deployment as completed.

## Accounts and secrets

- [ ] Register the web callback with a real OIDC issuer; configure exact HTTPS issuer, client id, redirect URI and scopes. Decide auto-provisioning and explicitly link existing identities. Record a successful login, logout, expiry and revoke test.
- [ ] Provision HTTPS Vault KV v2. Create a least-privilege policy for the required mounts/paths. Inject `VAULT_TOKEN` from the infrastructure secret manager, never a committed file. Prove create/resolve/rotate/revoke and audit behavior with a canary.
- [ ] Generate random service `API_KEY` and optional `METRICS_TOKEN`, each at least 32 characters; store/rotate through the infrastructure secret manager.
- [ ] If repository writes are enabled, install a GitHub App only on a disposable test repository, use its PEM from Vault, and verify the exact requested repository/permissions and revocation.
- [ ] Choose a live deployment platform and implement/test its adapter before enabling it. No provider is implemented in this revision.

## Infrastructure and configuration

- [ ] Provision PostgreSQL 16 or compatible supported PostgreSQL, TLS/private access, connection pool budget, PITR and encrypted off-host backups.
- [ ] Provision persistent artifact/workspace storage with capacity, access boundaries, backup and restore procedure.
- [ ] Provision the API/web network boundary: only the TLS reverse proxy is public; API, database, metrics and worker interfaces are private.
- [ ] Provision a dedicated trusted sandbox worker host with Docker and gVisor `runsc`. Keep the Docker daemon out of API/web containers and prevent sandbox network access. Validate the worker daemon access design before enablement.
- [ ] Configure HTTPS OIDC values, strict `CORS_ALLOWED_ORIGINS`, PostgreSQL `DATABASE_URL`, `AUTH_MODE=oidc`, `SECRET_PROVIDER=vault`, `SANDBOX_BACKEND=docker`, `SANDBOX_ISOLATION=hardened`, `SANDBOX_OCI_RUNTIME=runsc`, budgets, log format and bounded limits.
- [ ] Keep `ALLOW_DEV_IDENTITY_HEADER=false`, `LLM_BUDGET_POLICY=enforce`, `DELIVERY_FAKE_PROVIDERS=false`, and fake LLM/sandbox modes disabled.
- [ ] Build and digest-pin all curated sandbox and Quality tool images in a controlled process; populate offline advisory data if dependency scans are expected to pass.
- [ ] Define log/metric sinks, retention, alert owners, rate limits, TLS certificate renewal and incident response.

## Verification commands (run in a disposable/staging environment)

```powershell
# At repository root; never source production secrets into a shell transcript.
.venv312\Scripts\python.exe scripts/check_production_config.py
.venv312\Scripts\python.exe -m alembic upgrade head
.venv312\Scripts\python.exe -m alembic check
.venv312\Scripts\python.exe -m pytest -q --ignore=tests/test_parser.py
Set-Location web
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm run scan:bundle
npm run e2e
```

Production preflight exits nonzero until required settings are valid. The Python command explicitly ignores the protected parser script. Do not run against production databases; use disposable databases.

## Data safety and sign-off

- [ ] Restore a recent backup into an empty disposable PostgreSQL database and separate artifact volume; verify row counts and hashes.
- [ ] Exercise `/health/live`, `/health/ready`, authenticated readiness and a complete disposable-tenant lifecycle.
- [ ] Review generated config, image digests, dependency audit, outbound network policy and exact public routes.
- [ ] Review readiness checks. Resolve all critical/high blockers with evidence; do not waive them by changing status labels.
- [ ] Obtain security, operations, product and data-owner sign-off, plus a separate explicit deployment authorization.
