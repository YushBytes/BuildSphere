# Api contracts

All endpoints use the existing API key, server-side account identity, and authorization under /v1/projects/{project_id}/repository.

- GET /snapshots/{snapshot_id}/context resolves account, project, version and capabilities.
- GET /snapshots/{snapshot_id}/analyses/{analysis_id}/semantic returns a bounded topology.
- GET /snapshots/{snapshot_id}/analyses/{analysis_id}/evidence/{symbol_id} resolves source evidence.
- GET /local-ai returns pinned model availability.
- POST /explanations accepts version_id, analysis_id, symbol_id and question and returns a job.
- GET /explanations/{run_id} reads fenced status and completed result.
- POST /explanations/{run_id}/cancel applies existing initiator/admin authorization.

The normal frontend proxy forwards these routes and holds the service key on the server.
