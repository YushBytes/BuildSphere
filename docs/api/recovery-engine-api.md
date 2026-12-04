# Recovery Engine API (Phase 8)

**Base path:** `/v1/projects/{project_id}/recovery`

**Every request needs** `X-API-Key` and `X-User-Id` (the development identity stub, ADR-012; **not** production authentication). Membership of the project's organization is required (`403`); ids from another project return `404`; **admin** routes need the owner or admin role and are audited. Errors are JSON `{"code", "detail"}`. Long-running work runs in Boom; responses return immediately.

## Policies

| Method | Path | Notes |
|---|---|---|
| GET | `/policies` | Default policy, effective policy and version, project versions |
| PUT | `/policies` | **admin**. `{"document": {...}}` validated (`422 invalid_policy`), stored as a new version with its sha256. Fields: `supported_categories`, `allowed_risk_levels` (LOW/MEDIUM/HIGH; PROHIBITED is never allowed), `max_repair_attempts`, `max_patch_bytes`, `max_files_changed`, `max_changed_lines`, `max_llm_tokens_per_case`, `max_execution_seconds`, `quality_profile` (`baseline` or a profile id), `rollback` (`manual` / `automatic_on_failed_verification`), `human_review_on`. No auto-approval field exists |

## Cases

| Method | Path | Notes |
|---|---|---|
| POST | `/cases/from-quality` | `202`. `{"quality_run_id", "finding_ids": [...], "check_ids": [...], "description"?}` (at least one target). The run must be completed and in this project; findings and checks must belong to it. Starts `recovery_analysis@1` |
| POST | `/cases` | `202`. Manual case: exactly one of `snapshot_id` or `workspace_id` + `workspace_revision`; `description` (≥ 10 chars); optional `category` (recorded as unverified), `paths`, `baseline_run_id` (completed, same revision) |
| GET | `/cases?state&limit&offset` | Newest first |
| GET | `/cases/{id}` | State, baseline (snapshot, base workspace, revision), current revision, policy version, classification, diagnosis, proposals, attempts |
| GET | `/cases/{id}/diagnosis` | Classification and diagnosis (observations, root cause with basis, hypotheses, inferences, unknowns, repairability, recommended action). `409 not_diagnosed` |
| POST | `/cases/{id}/cancel` | Cancels the case, its runs and child runs (agents, sandbox jobs, quality runs); invalidates pending approvals. `409 invalid_state` for terminal/verified cases |
| GET | `/cases/{id}/events` | State history (from, to, actor, reason) and the Boom events of every related run |
| GET | `/history?limit` | Cases with their state history and attempts |

## Proposals and approval

| Method | Path | Notes |
|---|---|---|
| POST | `/cases/{id}/proposals` | `202`. Generates a new proposal revision (`recovery_proposal@1`), within `max_repair_attempts`; invalidates approvals of earlier proposals. `409 not_diagnosed`, `attempt_limit`, `invalid_state` |
| GET | `/cases/{id}/proposals` | All revisions with status (`ready`, `approved`, `rejected`, `applied`, `superseded`, `prohibited`, `blocked`), risk and hash |
| GET | `/cases/{id}/proposals/{pid}` | Full proposal: files with base/new hashes and reasons, the structured patch, unified diffs, risk reasons, explanation, application plan, verification plan, proposal hash, `hash_valid`, approval history |
| POST | `/cases/{id}/proposals/{pid}/request-approval` | `PROPOSAL_READY → AWAITING_APPROVAL` for the current, ready proposal |
| POST | `/cases/{id}/proposals/{pid}/approval` | **admin**. `{"decision": "approved"|"rejected", "proposal_sha256", "acknowledge_high_risk"?, "note"?}`. The hash must equal the stored proposal and its recomputation (`409 proposal_mismatch`); the base revision must be unchanged (`409 stale_proposal`); PROHIBITED is never approvable (`422 prohibited_repair`); HIGH needs `acknowledge_high_risk: true` (`422 high_risk_acknowledgement_required`) |
| POST | `/cases/{id}/start` | **admin**. Applies the approved, current proposal (`recovery_repair@1`); idempotent per approval (repeat → `200` with the same attempt). `409 not_approved` |

## Results

| Method | Path | Notes |
|---|---|---|
| GET | `/cases/{id}/files` | Changed files with base/new hashes, reasons and diffs; whether applied or rolled back; base and repaired revisions |
| GET | `/cases/{id}/verification` | Latest attempt: outcome, verification quality run, repaired revision, gate, per-target result, outcome reasons, evidence (patch, sandbox outputs, spec hash, runtime profile) |
| GET | `/cases/{id}/comparison` | Baseline comparison: targets, resolved, remaining, not re-verified, new, severity changes, check changes and regressions, incomplete checks, limitations. `409 not_compared` |
| POST | `/cases/{id}/rollback` | **admin**. `{"reason"}` (≥ 10 chars). Restores the repair workspace to the base revision (hash-verified); history kept. `409 nothing_to_roll_back`, `already_rolled_back`; `rollback_failed` when the workspace cannot be restored |
| GET | `/cases/{id}/report?format=json|markdown&kind=analysis|repair|rollback|decision` | Latest report (artifact; `X-Report-Sha256`, `X-Report-Artifact-Id`, `X-Report-Kind`, `nosniff`); content hash-verified on read |
| POST | `/reconcile` | **admin**. Resumes steps whose child runs finished while a wake-up was missed |

## Events and audit

Boom events: `RECOVERY_STATE_CHANGED`, `RECOVERY_CLASSIFIED`, `RECOVERY_CHILD_STARTED`, `RECOVERY_CLEANED` (plus the child runs' own events and `QUALITY_APPROVAL_DELEGATED` on the verification run). Audit actions: `recovery.case.created`, `recovery.case.<state>` for every transition, `recovery.proposal.approved|rejected`, `recovery.repair.started`, `recovery.policy.updated`.

## Agents

`root_cause_analyst@1` and `repair_planner@1` run as child agent executions created by the workflow (they can also be invoked directly with `{"case_id"}`). Tools: `recovery.get_case@1`, `recovery.read_file@1` (read-only, `recovery.read`, change scope only, secrets redacted). Provider prompts are never exposed by this API.
