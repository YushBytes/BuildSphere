# Backup and disaster recovery

Tooling: `scripts/backup_restore.py` (library: `src/platform/backup.py`). Decision: ADR-023.

## What is protected

| Data | Where | Backed up by | Notes |
|---|---|---|---|
| Platform state: organizations, projects, users, memberships, workflow runs, tasks, events, approvals, domain records (quality, recovery, delivery, bench), usage ledger and budgets, audit history, sessions, secret **metadata** | PostgreSQL | `pg_dump -Fc` (consistent snapshot) | Row counts recorded per table in the manifest |
| Artifacts (reports, snapshots, plans, releases, change sets) | `WORKSPACE_ROOT/orgs/<org>/projects/<project>/artifacts/…` (content-addressed) | Copied blob by blob, each verified against its recorded SHA-256 | A blob missing or not matching its hash stops the backup |
| Configuration | Environment and secret store | **Not** in backups | Keep deployment configuration in version-controlled infrastructure code |
| Secret values | Secret store (Vault) | **Never** by BuildSphere | Use the store's own snapshot tooling (for example Vault raft snapshots), encrypted and access-controlled |
| Transient state | Rate-limit windows, worker heartbeats, pending login states | Excluded | Rebuilt automatically |

## Policy assumptions (targets, not achievements)

These are **initial targets** an operator must provision for. They have not been demonstrated in a production
environment, because none exists.

| | Target | How it is met |
|---|---|---|
| RPO | ≤ 24 h with daily backups; ≤ 15 min if WAL archiving or PITR is enabled on PostgreSQL | Schedule `backup` daily; enable PITR in the database service |
| RTO | ≤ 4 h for a full restore of a medium installation | Restore procedure below; practise it monthly |
| Frequency | Daily full backup; continuous WAL with PITR | Scheduler (cron, Kubernetes CronJob) |
| Retention | 7 daily, 4 weekly, 12 monthly | Storage lifecycle rules |
| Encryption | At rest (storage-level encryption, for example SSE-KMS) and in transit (TLS) | Storage configuration |
| Access | Write-only credential for the backup job; restore access for named operators only | IAM |
| Integrity | Manifest SHA-256 plus a per-file SHA-256 | `verify-backup` before every restore |
| Off-host | Backups leave the database and artifact hosts; at least one copy in another region | Storage replication |

What CI demonstrates on every commit:

- backup, restore into an empty database and verify, on PostgreSQL 16 (the operator tool end to end);
- a full round trip with real data, tamper detection and missing-blob detection (`tests/operations`, SQLite always,
  PostgreSQL in CI).

## Procedures

### Backup

```bash
DATABASE_URL=postgresql+psycopg2://... WORKSPACE_ROOT=/srv/buildsphere/outputs \
  python scripts/backup_restore.py backup --out /backups/$(date -u +%Y-%m-%dT%H%M)
```

Use PostgreSQL client tools of the **same major version as the server** (set `PG_BIN_DIR`, for example `/usr/lib/postgresql/16/bin`). The tool refuses a `pg_dump` newer than the server, because newer dump output may not restore into an older server. CI found exactly this: pg_dump 17 writes `SET transaction_timeout`, which PostgreSQL 16 rejects. The output directory must be new and empty. The command prints table and artifact counts and the Alembic revision.
It never prints the database URL. It also records a marker so the readiness view can show the last backup.

### Verify a backup (before relying on it)

```bash
python scripts/backup_restore.py verify-backup --backup /backups/<id>
```

This checks the manifest checksum, the database file hash and every artifact hash.

### Restore (into a NEW, EMPTY database)

1. Provision a new PostgreSQL database and an empty artifact volume. **Never restore over a live database**: the tool
   refuses a target that has tables.
2. Run `verify-backup`.
3. Restore:
   ```bash
   python scripts/backup_restore.py restore --backup /backups/<id> \
     --database-url postgresql+psycopg2://.../buildsphere_restored --workspace-root /srv/restored/outputs \
     --record-in /srv/buildsphere/outputs   # records the restore-test result for readiness
   ```
   The tool restores the dump, upgrades the schema to this code's migration head (migration compatibility), copies
   and verifies the artifacts, and runs `verify`:
   - artifact hashes;
   - foreign keys (SQLite) or `--exit-on-error` restore (PostgreSQL);
   - no task without its run;
   - terminal runs have completion times;
   - row counts equal the manifest (audit history included).
4. Point API instances and workers at the restored database and volume. Start workers last.
5. After a restore: run `python scripts/ops.py reconcile-usage` and the domain reconcile endpoints (`/quality/reconcile`,
   `/recovery/reconcile`, `/sandbox/reconcile`, `/delivery/reconcile`), so runs whose wake-ups were in flight
   continue. Then revoke all sessions if the incident involved credentials (`scripts/ops.py revoke-sessions`).

### Disaster scenarios

| Scenario | Response |
|---|---|
| Database lost | Restore the latest backup (or PITR) into a new database; follow the restore procedure |
| Artifact volume lost | Restore the latest backup's artifacts; `verify` lists any artifact newer than the backup as missing |
| Corrupted artifact | Reads fail closed (`ARTIFACT_INTEGRITY_FAILED`); restore the blob from a backup with a matching hash |
| Secret store lost | Restore it with its own tooling. BuildSphere references stay valid if paths and versions are restored; otherwise rotate the affected secrets |
| Credential compromise | Rotate the secret (`/secrets/{id}/rotate`), or revoke it. Revoke all sessions of affected users. Rotate `API_KEY` and `METRICS_TOKEN` |
| Region outage | Restore into another region from off-host copies; update DNS and OIDC redirect URIs |

## Monthly restore test

Restore the newest backup into a disposable environment with `--record-in` pointing at production's workspace root.
The readiness check `data.restore_test` then shows the date and outcome.
