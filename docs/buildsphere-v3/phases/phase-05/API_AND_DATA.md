# Phase 5 API and data

All routes below share `/v1/projects/{project_id}/repository`, service-key protection and independent authenticated project authorization. Production identity remains fail-closed. Browser requests use the existing same-origin Next proxy; the service key stays server-side.

| Method/path | Purpose |
|---|---|
| GET `/acquisition/capabilities` | Installation limits, source options and truthful parser/private-access scope |
| POST `/acquisition/preview` | GitHub repository/revision verification or website syntax-only preview |
| POST `/imports/github` | Existing import, extended with optional managed `credential_ref` and verified `expected_commit_sha` |
| POST `/imports/archive` | Existing bounded raw upload with content-based idempotency |
| POST `/imports/specification` | Bounded raw UTF-8 API document, safe parsing before queueing |
| POST `/imports/website` | Queue bounded public metadata acquisition |
| POST `/snapshots/{id}/reanalyze` | Analyze an existing scoped source version without creating another snapshot |
| GET `/acquisition/summary/{analysis_id}` | Bounded overview, coverage, technology evidence, unknowns and graph counts |
| GET `/imports/{id}` | Existing durable run/tasks plus safe per-acquisition provenance |
| POST `/imports/{id}/cancel` | Existing cancellation; retry uses the existing run resume API |

The old `/imports/private` endpoint remains a compatibility rejection and points callers to managed-reference GitHub import. It does not accept raw credentials. Unknown request fields are refused. Website inputs do not accept repository credentials, revisions, query credentials or arbitrary filesystem paths.

Existing SQLAlchemy/Alembic tables store snapshots, file inventory, analyses, tasks, events, artifacts and graph entities/edges. No Phase 5 table or migration was necessary. Existing uniqueness/index/fencing and tenant boundaries remain authoritative; PostgreSQL and SQLite verification must cover the final change.

Snapshot identity uses the normalized included inventory/content manifest. Secret-excluded and unreadable entries do not establish byte-level identity of excluded contents. Two commits with equivalent analyzable content can reuse a snapshot: its original provenance stays immutable and the new run retains its separately verified acquisition commit/time. An analysis run is not another source version.

Raw uploaded archives remain authorized durable artifacts and may contain original secret-bearing files; they are not rewritten or falsely described as secret-free. Derived source excerpts independently verify scope/content hash and withhold detected sensitive source. Full source graphs/archives are not returned by the new summary endpoint. Graph and file APIs retain bounded pagination and existing report-size controls.
