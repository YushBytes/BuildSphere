# Workspace API, persistence and lifecycle

Every endpoint remains behind the platform service API key and the existing current-user resolver. Organization reads/classification require current membership; project context/visits require project access; metadata, archive and restore require owner/admin. No request supplies the authoritative user or organization of a project. Project create/update schemas now reject extra ownership/role fields.

The workflow-owned workspace router is registered in api.py, the application composition root, with its own explicit require_api_key dependency. The platform package does not import the workflow package. This preserves the existing architecture invariant and service-key boundary independently of URL prefix.

| API | Contract and bounds |
|---|---|
| GET /platform/organizations/{id}/workspace | q up to 200 characters, literal name/description substring; state allowlist; analyzed language; active/archived/all; sort activity/updated/name/recent; limit 1–50, offset 0–100000. Returns items/total/limit/offset, factual summary, up to six personal recent projects, four attention projects and six audit actions. |
| GET /platform/projects/{id}/workspace | One authorized project's latest source, analysis and repository workflow context, with bounded file inventory preview. |
| POST /platform/projects/{id}/visit | Valid tool allowlist, optional scoped source-version ID and observed_at. Current user is resolved server-side. Atomic SQLite/PostgreSQL upsert rejects older observations and retains one row per user/project. Clock-skew window is bounded; raw URLs, source contents and prompts are never stored. |
| POST /platform/organizations/{id}/workspace/classify | Strict text-only body, max 12,000 characters. Deterministically recognizes GitHub, website/API URL, JSON OpenAPI/Swagger structure or natural-language intent. No fetch, inference, execution or database persistence of the submitted text. Matching GitHub snapshots return at most five authorized project duplicates. Structural recognition does not certify an API specification as valid. |
| POST /platform/projects/{id}/restore | Owner/admin only; idempotently clears the existing archive marker through the project domain service and records an audit action. Original project ID, memberships and resources are retained. |
| Existing project list | Optional limit 1–100 added without changing the legacy unlimited response when omitted. Application pickers explicitly request 100; the new library uses server pagination to search all authorized projects. A saved project outside the picker page is independently authorized before being reused. |

Search, sort and filtering run in the database before page retrieval. Latest snapshot, analysis and repository workflow are selected with stable window ordering. The portfolio uses a constant number of batched queries rather than per-project API fan-out. File previews include at most twelve actual paths per selected snapshot and at most six directory groups in the SVG. The shapes communicate file containment; no dependency relationship is invented.

## State meaning

Project lifecycle (draft/building/ready/etc.) remains separate from repository analysis. Pending repository runs display as queued; running, cancelling, waiting_approval, failed and cancelled come directly from the existing workflow state machine. Ready source is based on a ready analysis. A snapshot without analysis displays analysis pending; a project without a snapshot displays no source yet. The newest failed attempt can coexist with an older usable source version; no progress percentage is fabricated.

Recent activity ordering compares genuine project metadata updates, snapshot creation, workflow updates and this user's recorded access. Recently opened ordering uses personal access only. Summary totals describe the selected archive collection, while the result total describes the search/filter. These distinct denominators are intentional.

Visits finish as small same-origin keepalive writes across navigation, not disposable reads. The backend's timestamp guard handles out-of-order delivery. Understand Source records its resolved authorized version and persists a user-selected version before changing its URL. Saved resume links reopen that version. Collection query keys include user, organization and filter values; reads forward cancellation signals. No previous workspace's page is used as placeholder data during a switch.

Polling is conditional at 20 seconds while pending/running repository work exists, stops in inactive/hidden views under the existing query-library defaults, and never invents progress. Review/resume uses the existing task inspector and engine transitions. Interrupted leases and crash recovery remain owned by that engine; no parallel state machine is added.

## Migration and retention

Revision a23456789bcd follows a123456789bc and adds pi_project_visits with a unique user/project key, an index over user/last_opened_at, cascading user/project references and a nullable source-version reference with SET NULL. Downgrade drops only this navigation table. Existing source and workflow schemas are unchanged. SQLite and PostgreSQL use their native atomic upsert.

Archive is reversible retention, not permanent deletion or cancellation of running jobs. Restore reuses retained resources and cannot leave duplicate project resources. The master's broader project-data deletion requirement remains visible in the scope reconciliation; this phase does not claim physical blob erasure or a completed retention/privacy deletion policy.

Website/API acquisition and the expanded import UX remain future scope. Recognized inputs receive honest supported destinations; GitHub can open the existing repository tools, and natural-language questions can be prepared in the existing project guide. No AI request runs until the user explicitly submits it. Optional goals reuse the existing project guidance instead of introducing a compulsory wizard.
