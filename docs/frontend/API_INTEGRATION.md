# API integration

All calls go through `web/src/lib/api/endpoints.ts`, then `client.ts`, then the server proxy at `/api/bs/<path>`. Every route below exists in the backend's OpenAPI schema; the UI calls no other endpoint.

The "Role" column is what the backend enforces:
- **member**: any project member;
- **admin**: workspace owner or admin.

Unless noted, loading shows a skeleton and errors show the backend's `code`/`detail` with a retry for transient failures.

## Identity and workspace

| UI | Endpoint | Role | Notes |
|---|---|---|---|
| Onboarding: create user | `POST /platform/users` | API key only | Development mode only: the only call allowed without an identity. Refused by the web server in `oidc` mode |
| Sign in / out (Phase 12) | `/api/auth/login`, `/api/auth/callback`, `/api/auth/logout` (web server) → `POST /auth/oidc/login`, `/auth/oidc/callback`, `/auth/logout` | none / session | Tokens stay in httpOnly cookies; the proxy forwards `Authorization: Bearer` |
| Readiness (Phase 12) | `GET /platform/readiness` | owner/admin | Real checks with evidence; no overall percentage |
| Bench (Phase 12) | `/v1/bench/suites…`, `/v1/projects/{id}/bench/…` | member (start: owner/admin) | Pages: overview, run detail, compare |
| Account menu, Settings | `GET /platform/users/me` | member | |
| Workspace selector | `GET /platform/organizations` | member | **Added in Phase 10**; returns only the caller's memberships |
| Settings: create workspace | `POST /platform/organizations` | member | |
| Settings: members | `GET /platform/organizations/{id}/members` | member | Invitations and role changes: no endpoint (shown as unavailable) |
| Settings: budgets | `GET /platform/organizations/{id}/budgets` | member | Read-only in the UI |
| Activity | `GET /platform/organizations/{id}/audit-logs`, `GET /platform/projects/{id}/audit-logs` | member | Complete lists; paged in the browser; read-only |

## Projects

| UI | Endpoint | Role |
|---|---|---|
| Projects list | `GET /platform/organizations/{id}/projects?include_archived=` | member |
| New project | `POST /platform/organizations/{id}/projects` `{name, description}` | member |
| Overview, edit | `GET`/`PATCH /platform/projects/{id}` | member |
| Archive | `POST /platform/projects/{id}/archive` | admin |
| Usage | `GET /v1/projects/{id}/usage` | member |

There is no project deletion endpoint, so the UI offers archive only.

## BuildSphere Intelligence

| UI | Endpoint | Notes |
|---|---|---|
| Stages | `GET /v1/projects/{id}/intelligence` | Artifact versions, staleness, decision, readiness, clarification counts |
| Idea | `GET`/`PUT …/intelligence/idea` | 404 means none submitted yet |
| Artifacts | `GET …/intelligence/artifacts/{requirements,srs,feasibility,technology,architecture,specification}` | |
| SRS | `GET …/intelligence/srs/versions/{v}/markdown` | Markdown text |
| Clarifications | `GET …/clarifications`, `POST …/clarifications/answers`, `POST …/clarifications/{q}/dismiss` | |
| Brief run | `POST …/brief-runs`, `GET …/brief-runs/{run}` | Polled while running; the latest run is found via `GET /v1/projects/{id}/runs` |
| Approve brief | `POST …/brief-runs/{run}/approval` `{decision, content_sha256}` | Exact snapshot hash; checkbox confirmation |

## Project Intelligence and X-Ray

| UI | Endpoint |
|---|---|
| Imports | `GET …/repository/imports`, `POST …/repository/imports/github`, `POST …/repository/imports/archive` (zip body) |
| Snapshots, files | `GET …/repository/snapshots[/{id}]`, `GET …/snapshots/{id}/files?language=&limit=&offset=` |
| Analyses | `GET …/repository/analyses[/{id}]` |
| Reports | `GET …/analyses/{id}/reports/{dependencies,api-database,architecture}` |
| Risk indicators | `GET …/analyses/{id}/findings`, labelled as static indicators |
| Documentation | `GET …/analyses/{id}/docs`, `GET …/docs/{name}` |
| X-Ray | `GET …/analyses/{id}/graph?limit=2000`, `GET …/graph/nodes/{node}` (neighbours and edges with evidence) |

Private repository import (`…/imports/private`) is not offered: it needs the credentials vault, which does not exist.

## Workflows, agents, sandbox

| UI | Endpoint | Role |
|---|---|---|
| Runs | `GET /v1/projects/{id}/runs?status=&limit=&offset=`, `GET …/runs/{run}`, `GET …/runs/{run}/tasks/{task}` | member |
| Live events | `GET …/runs/{run}/events?after=` (SSE) | member |
| Cancel, resume | `POST …/runs/{run}/cancel`, `POST …/runs/{run}/resume` (with a consequence dialog) | backend decides |
| Agents | `GET /v1/agents`, `GET …/agent-executions[/{id}]`, `…/actions`, `…/approvals` | member |
| Agent tool approval | `POST …/agent-approvals/{approval}/decision` `{decision, operation_sha256}` | as configured |
| Sandbox | `GET …/sandbox/workspaces`, `GET …/sandbox/executions[/{id}]`, `…/logs` (text), `…/artifacts` | member |
| Sandbox approval, cancel | `POST …/sandbox/executions/{id}/approval` `{decision, spec_sha256}`, `POST …/cancel` | admin |

## Quality Guardian

| UI | Endpoint | Role |
|---|---|---|
| Runs, start | `GET …/quality/runs`, `POST …/quality/runs` `{snapshot_id, profile}` | member |
| Run, gate, checks, findings, plan | `GET …/quality/runs/{id}`, `…/gate`, `…/checks`, `…/findings?severity=`, `…/plan` | member |
| Plan approval | `POST …/quality/runs/{id}/approval` `{decision, plan_sha256}` | admin |
| Reports | `GET …/quality/runs/{id}/report?format=json\|markdown` (download links) | member |
| Waiver | `PUT …/quality/findings/{fingerprint}/suppression` `{status, reason≥10}` | admin; audited; never changes the gate from the UI |
| Profiles, capabilities | `GET …/quality/profiles`, `GET …/quality/capabilities` | member |

## Recovery Engine

| UI | Endpoint | Role |
|---|---|---|
| Cases, open from quality | `GET …/recovery/cases[/{id}]`, `POST …/recovery/cases/from-quality` | member |
| Proposal | `GET …/cases/{id}/proposals/{p}` (diffs, risk, hash validity, plans) | member |
| Approve, reject | `POST …/proposals/{p}/request-approval` (when PROPOSAL_READY), then `POST …/proposals/{p}/approval` `{decision, proposal_sha256, acknowledge_high_risk}` | admin |
| Apply, roll back | `POST …/cases/{id}/start`, `POST …/cases/{id}/rollback` `{reason}` | admin |
| Verification | `GET …/cases/{id}/verification`, `…/comparison`, `…/events` | member |

## Delivery Platform

| UI | Endpoint | Role |
|---|---|---|
| Capabilities | `GET …/delivery/capabilities` | member (drives what is offered and labelled) |
| Repositories | `GET`/`POST …/delivery/repositories`; branches `GET …/repositories/{id}/branches` | connect: admin |
| Cases | `GET …/delivery/cases[/{id}]`, `POST …/delivery/cases`, `…/events`, `…/changeset`, `…/report` | member (a waiver needs admin) |
| Change-set approval | `POST …/cases/{id}/approval` `{decision, changeset_sha256}` | admin |
| Releases | `POST …/cases/{id}/releases`, `GET …/releases[/{id}]`, `…/provenance`, `…/artifact` | create and approve: admin |
| Release approval | `POST …/releases/{id}/approval` `{artifact_sha256}` | admin |
| Targets, environments | `GET`/`POST …/delivery/targets`, `GET`/`POST …/delivery/environments` | admin |
| Deployments | `POST …/cases/{id}/deployments`, `GET …/deployments[/{id}]` | per environment; production admin |
| Plan approval, rollback, health | `POST …/deployments/{id}/approval` `{decision, plan_sha256}`, `POST …/rollback` `{reason}`, `POST …/health` | admin / admin / member |

## Approval Center sources

For up to 12 active projects, polled every 30 s:

| Approval | Source |
|---|---|
| Engineering Brief | `runs?status=waiting_approval`, workflow `engineering_brief` |
| Quality plans | `quality/runs?status=awaiting_approval` |
| Sandbox executions | executions with status `awaiting_approval` |
| Recovery proposals | cases with state `AWAITING_APPROVAL` |
| Repository delivery and deployment plans | `delivery/cases?state=AWAITING_APPROVAL` (by stage) |
| Releases | releases with state `ready` |
| Agent tool calls | `agent-approvals?status=pending` (Phase 11; read-only list, decided on the execution page) |

Each item links to the page that shows the exact operation; decisions are always made there.

## Errors

The backend uses three error shapes. All three become `ApiError`, and validation messages never echo request values.

| Shape | Example |
|---|---|
| `{"detail": "…"}` | platform errors |
| `{"code": "…", "detail": "…", …}` | domain errors |
| `{"detail": [{"loc", "msg", …}]}` | FastAPI validation |

The proxy adds its own errors:

| Code | Status | Meaning |
|---|---|---|
| `identity_required` | 401 | No identity is selected |
| `frontend_not_configured` | 503 | The server has no API URL or key |
| `upstream_unreachable` | 502 | The API could not be reached |
| `upstream_timeout` | 504 | The API did not answer in 30 s |
| `not_found` | 404 | The path is not on the allow-list |
