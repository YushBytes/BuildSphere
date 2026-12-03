# Intelligence API (v1)

Base path: **`/v1/projects/{project_id}/intelligence`**

**Authentication** (every route):
- `X-API-Key`: service key.
- `X-User-Id`: an **unverified** development identity stub (`AUTH_MODE=dev_header`, ADR-012), enabled only when `ALLOW_DEV_IDENTITY_HEADER` is true. It is not end-user authentication.

**Authorization:** the user must be a member of the project's organization. Non-members get **403**; a nonexistent project gives **404**.

The interactive OpenAPI schema is served at `/docs` when the API is running.

## Endpoints

| Method | Path | Purpose | Success |
|---|---|---|---|
| `PUT` | `/idea` | Submit or update the idea (`IdeaInput`); identical content returns the latest revision | 201 new revision / 200 unchanged |
| `GET` | `/idea` | Latest idea revision | 200 |
| `GET` | `/idea/revisions?limit&offset` | Revision history (newest first) | 200 `Page` |
| `GET` | `` (base path) | Overview: idea revision, latest artifact versions with `stale` flags, clarification counts | 200 |
| `POST` | `/brief-runs` | **Generate asynchronously** through Boom (`engineering_brief@1`); see [workflows-api.md](workflows-api.md) | 202 run |
| `GET` | `/brief-runs/{run_id}` | Run status, tasks, snapshot and approval state | 200 |
| `POST` | `/brief-runs/{run_id}/approval` | Owner/admin approves or rejects the run's snapshot (hash echoed) | 200 |
| `PUT` | `/requirements` | Save a user-edited `RequirementSet` as a new version (`generated_by: user`) | 201 artifact |
| `GET` | `/clarifications?status=open\|answered\|dismissed` | Questions with answer history | 200 |
| `POST` | `/clarifications/answers` | `{"answers":[{"question_id":"Q-001","answer":"..."}]}` (1–50); all ids validated before any write | 200 updated questions |
| `POST` | `/clarifications/{question_id}/dismiss` | `{"reason": "...", "assumption": "..."}`; blocking questions need an assumption of at least 10 characters | 200 (422 `invalid_resolution`) |
| `POST` | `/{kind}/generate`, `/clarifications/generate` | **Retired in Phase 3** (synchronous LLM calls in the API process) | 410 `endpoint_retired` |
| `GET` | `/artifacts/{kind}` | Latest artifact of a kind | 200 |
| `GET` | `/artifacts/{kind}/versions?limit&offset` | Version history without content | 200 `Page` |
| `GET` | `/artifacts/{kind}/versions/{version}` | One version with content | 200 |
| `GET` | `/srs/versions/{version}/markdown` | SRS rendered as Markdown | 200 `text/markdown` |
| `GET` | `/specification` | Current `ProjectSpecification` (contract v1) with readiness validation, assembled live | 200 |
| `POST` | `/specification/snapshots` | Freeze the current specification as a `specification` artifact (no LLM) | 201 artifact |
| `POST`/`GET` | `/specification/snapshots/{version}/decision` | Owner/admin decision bound to the snapshot hash (ADR-009); prefer the brief-run approval endpoint, which also advances the run | 201 / 200 |

Artifact kinds: `requirements`, `clarification_round`, `srs`, `feasibility`, `technology`, `architecture`, `specification`.

### Artifact response

```json
{
  "id": "…", "kind": "srs", "version": 2, "schema_version": "1.0",
  "idea_revision": 1, "based_on": {"requirements": 3},
  "generated_by": "llm", "content_sha256": "…64 hex…",
  "provider": "gemini", "model": "…", "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
  "warnings": [], "created_by": "…", "created_at": "…",
  "content": { "...": "contract document" }
}
```

The content schemas are the Pydantic models in `src/intelligence/contracts/v1.py`. The specification's JSON Schema is published at `packages/contracts/intelligence/project-specification.v1.schema.json`.

## Errors

All errors are JSON `{"detail": "...", "code": "..."}`. Raw model output and provider details are never included.

| Status | `code` | When |
|---|---|---|
| 401 | — | Missing or invalid `X-API-Key`, or unknown user |
| 403 | — | Not a member of the project's organization |
| 404 | `not_found` | Unknown project, artifact, version or question |
| 409 | `precondition_failed` | A prerequisite is missing (e.g. SRS before requirements, anything before an idea) |
| 409 | `version_conflict` | A concurrent write took the version number; retry |
| 422 | — | Input validation failed (sizes, types, id formats, inconsistent requirement edits) |
| 429 | `generation_limit_exceeded` | Project generation budget used up (`Retry-After: 3600`) |
| 502 | `invalid_ai_output` | Model output failed validation after one repair; `issues` lists field-level problems |
| 502 | `ai_provider_error` | Provider rejected the request |
| 503 | `ai_provider_unavailable` | Provider rate limit or outage (`Retry-After: 30`) |
| 503 | `ai_provider_not_configured` | No or invalid provider credentials |
| 504 | `ai_provider_timeout` | Provider timed out |

## Typical workflow

```bash
BASE=http://localhost:8000/v1/projects/$PROJECT_ID/intelligence
curl -X PUT  $BASE/idea ... -d '{"title":"FitSlot","description":"Gym members book classes ..."}'
curl -X POST $BASE/brief-runs ...                 # 202 {"id": RUN, "status": "pending", ...}
curl $BASE/brief-runs/$RUN ...                    # poll, or stream /v1/projects/$PROJECT_ID/runs/$RUN/events
curl "$BASE/clarifications?status=open" ...       # if approval == "not_ready": answer / dismiss
curl -X POST $BASE/clarifications/answers ... -d '{"answers":[{"question_id":"Q-001","answer":"Email login"}]}'
curl -X POST $BASE/brief-runs ...                 # regenerates only stale steps; stops at approval
curl -X POST $BASE/brief-runs/$RUN2/approval ... -d '{"decision":"approved","content_sha256":"<snapshot.content_sha256>"}'
curl -X POST http://localhost:8000/v1/projects/$PROJECT_ID/planning-runs ... -d '{"snapshot_version": 2}'
```

Generation needs a usage budget when `LLM_BUDGET_POLICY=enforce` (always in production); see [workflows-api.md](workflows-api.md#usage-and-budgets-adr-008).
