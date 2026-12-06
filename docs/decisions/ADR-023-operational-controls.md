# ADR-023: Operational controls: rate limits, usage reconciliation, observability, backups

- Status: Accepted (Phase 12).

## Decisions

- **Rate limiting in the shared database**, with fixed one-minute windows per IP, authentication route, user, write
  and organization. It needs no new infrastructure (Redis) and holds across every worker and instance, because the
  counts live in PostgreSQL. It fails closed when its database is unavailable. Measured cost: see the performance
  section of OBSERVABILITY_AND_RUNBOOKS.md (heavy tail latency on SQLite, which production does not allow).
- **Usage reservations** older than `USAGE_RESERVATION_STALE_SECONDS` are settled at their full reserved size by
  worker housekeeping. They are charged, never released, because a provider call may have happened before a crash.
- **Observability**:
  - request ids;
  - JSON logs with correlation identifiers (never bodies, tokens or values);
  - `/metrics` with bounded labels (route templates, states, outcomes; never identifiers), protected by
    `METRICS_TOKEN` or the API key;
  - domain gauges read from the database at scrape time;
  - liveness, readiness and dependency health kept separate.
- **Backups**: a database copy (pg_dump custom format) plus every registered artifact blob, with a hashed manifest.
  Restores go only into an empty database, are verified before writing, are followed by a migration upgrade, and end
  with integrity checks. Secret values are never part of a backup.
- **Readiness**: an in-product evaluation where each check carries evidence and a verification level, with no overall
  percentage.
