# Quality Guardian API (Phase 7)

**Base path:** `/v1/projects/{project_id}/quality`

**Every request needs:**
- `X-API-Key`;
- `X-User-Id`, the development identity stub (ADR-012). It is **not** production authentication.

**Access:** membership of the project's organization (`403` otherwise); ids from another project return `404`; **admin** routes require the owner or admin role and are audited. Errors are JSON `{"code", "detail"}`.

## Profiles and capabilities

| Method | Path | Notes |
|---|---|---|
| GET | `/profiles` | Versioned profiles (checks, required checks, gate rules, limits) and the project's current override |
| GET | `/capabilities` | Sandbox availability, runtime profile, configured images, advisory database identity or why it is unavailable, harness labels and hashes, per-ecosystem support |

## Runs

| Method | Path | Notes |
|---|---|---|
| POST | `/runs` | `202`. Body: exactly one of `snapshot_id` or (`workspace_id` + `workspace_revision`); `profile` (`quick`/`standard`/`comprehensive`, default `standard`), `profile_version` (1), optional `baseline_run_id`, `commit_sha`. Optional `Idempotency-Key` (same key + same body → `200` and the same run; different body → `409`). Errors: `422 unknown_profile`, `404 snapshot_not_found`/`workspace_not_found`/`baseline_not_found`, `409 workspace_revision_mismatch` |
| GET | `/runs?status&limit&offset` | Newest first |
| GET | `/runs/{id}` | Status (`queued`, `running`, `awaiting_approval`, `completed`, `failed`, `cancelled`), input identity, revision, plan hash, approval state, gate outcome, check status counts, environment, resources, Boom tasks |
| GET | `/runs/{id}/plan` | Every planned sandbox execution (image, purpose, limits, network, command hash, harness label/sha256 **and source**), each check's planned status and reason. `409 plan_not_ready` |
| POST | `/runs/{id}/approval` | **admin**. `{"decision": "approved"|"rejected", "plan_sha256", "note"?}`. The hash must equal the plan awaiting approval (`409 plan_mismatch`); `409 not_waiting_for_approval`. Rejection records a `BLOCKED` gate decision |
| POST | `/runs/{id}/cancel` | Cancels the Boom run and its sandbox jobs. `409 already_finished` |

## Results

| Method | Path | Notes |
|---|---|---|
| GET | `/runs/{id}/checks` | All checks with status, reason code, tool, metrics, details, sandbox job id |
| GET | `/runs/{id}/tests?outcome&limit` | Test check status, counts, cases (id, outcome, message (redacted, bounded), file, line, duration), flaky signals |
| GET | `/runs/{id}/findings?check_id&category&severity&state&kind&limit&offset` | Findings |
| GET | `/runs/{id}/dependencies` | Dependency check (per-package results: `vulnerable` / `no_known_vulnerabilities` / `unknown` with reason; feed identity) + findings |
| GET | `/runs/{id}/secrets` | Secret check + findings (values always `[redacted]`) |
| GET | `/runs/{id}/architecture` | Architecture check (policy source and version, rules) + findings |
| GET | `/runs/{id}/evidence` | Evidence records (kind, artifact id, sha256) |
| GET | `/runs/{id}/gate` | Current decision and history. `409 gate_not_decided` |
| POST | `/runs/{id}/gate/evaluate` | **admin**. Re-applies the gate with current finding states (e.g. after a waiver); stores a new decision and new reports. Completed runs only |
| GET | `/runs/{id}/report?format=json|markdown` | Latest report; `X-Report-Sha256`, `X-Report-Artifact-Id`, `nosniff`. Content is hash-verified on read (`409 artifact_integrity_failed`) |
| GET | `/compare?base&head` | Two completed runs of this project: new / persisting / resolved / not re-verified findings, check status changes, newly failing/passing tests, flaky signals (same input only), gates |

## Finding lifecycle

| Method | Path | Notes |
|---|---|---|
| GET | `/findings/{fingerprint}` | Project-level state (first/last seen, suppression) and recent occurrences |
| PUT | `/findings/{fingerprint}/suppression` | **admin**. `{"status": "suppressed"|"accepted_risk", "reason" (10–2000 chars), "expires_at"?}`. `422 waiver_not_allowed` for accepted risk on critical findings or above the profile's limit |
| DELETE | `/findings/{fingerprint}/suppression` | **admin**. Revokes |

## Policies

| Method | Path | Notes |
|---|---|---|
| GET | `/policies/{architecture|profile_override}` | Latest version (or the default architecture policy) |
| PUT | `/policies/{architecture|profile_override}` | **admin**. `{"document": {...}}`, validated (`422 invalid_policy`), ≤ 256 KiB, stored as a new version with its sha256 |

Architecture policy document (`buildsphere.architecture-policy/1`):

```json
{"schema": "buildsphere.architecture-policy/1", "version": "3",
 "layers": [{"name": "api", "paths": ["src/api/**"]}, {"name": "domain", "paths": ["src/domain/**"]}],
 "rules": [
   {"id": "layering", "type": "layers"},
   {"id": "no-cycles", "type": "no_cycles", "level": "warning"},
   {"id": "domain-no-http", "type": "forbidden_import", "source": ["src/domain/**"], "modules": ["requests"]},
   {"id": "no-host-exec", "type": "forbidden_call", "modules": ["subprocess.*", "os.system"], "except_paths": ["src/sandbox/docker_backend.py"], "severity": "critical"},
   {"id": "deps", "type": "allowed_external", "modules": ["fastapi", "pydantic"], "level": "warning"}]}
```

Profile override: `{"add_checks": [], "require": [], "unrequire": [], "extra_gate_rules": [{"category", "min_severity", "min_confidence", "kinds"}], "limits": {"wall_clock_seconds": 900}}`.

## Maintenance

| Method | Path | Notes |
|---|---|---|
| POST | `/reconcile` | **admin**. Resumes verification steps whose sandbox jobs finished while a wake-up was missed (crash recovery); syncs runs whose Boom run ended |

## Events (Boom run stream)

`QUALITY_RUN_REQUESTED`, `QUALITY_INPUT_VERIFIED`, `QUALITY_PLAN_CREATED`, `QUALITY_APPROVAL_REQUESTED`, `QUALITY_APPROVAL_DECIDED`, `QUALITY_EXECUTION_SUBMITTED`, `QUALITY_CHECK_COMPLETED`, `QUALITY_EVIDENCE_AGGREGATED`, `QUALITY_GATE_DECIDED`, `QUALITY_REPORT_GENERATED`, `QUALITY_CLEANED`. Audit actions: `quality.run.started`, `quality.plan.approved|rejected`, `quality.run.cancelled`, `quality.finding.suppressed|accepted_risk|suppression_revoked`, `quality.gate.reevaluated`, `quality.policy.<kind>.updated`.

## Agent

`POST /v1/projects/{id}/agent-executions` with `{"agent_id": "quality_analyst", "input": {"quality_run_id": "..."}}`. Tools: `quality.get_summary@1`, `quality.list_findings@1` (read-only, `quality.read`). The output must cite ids from tool results and echo the gate outcome exactly; it never changes results.
