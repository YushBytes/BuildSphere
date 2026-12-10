# CI verification log

Checked 2026-12-10; exact run metadata and jobs were read through GitHub CLI APIs after a successful fetch. No CI configuration was modified.

| Scope | SHA | Branch | Trigger | Run | Result |
|---|---|---|---|---|---|
| Main baseline | `c66413a575650e04e872781b8c5165a35ada732a` | main | push | [47772205280](https://github.com/YushBytes/BuildSphere/actions/runs/47772205280) | Completed, success |
| V2 baseline | `efc68739f46addb65833e4997012ea4c6cd9aabc` | feature/buildsphere-v2 | push | [48352183295](https://github.com/YushBytes/BuildSphere/actions/runs/48352183295) | Completed, all seven jobs success |
| V2 PR baseline | `efc68739f46addb65833e4997012ea4c6cd9aabc` | feature/buildsphere-v2 | pull_request | [48352196892](https://github.com/YushBytes/BuildSphere/actions/runs/48352196892) | Completed, success |

Seven V2 push jobs: quality (lint/types/dependency audit), test (Python 3.12 PostgreSQL/SQLite), integration (cross-system/security), bench-ops (Bench/backup/performance/config), Docker/Compose/live browser integration, real gVisor sandbox/quality/recovery/delivery builds, frontend (lint/types/tests/build/audit/E2E). Individual job IDs, names and URLs are preserved in [V2 job API evidence](phases/phase-00/evidence/v2-ci-jobs.json) and [main job evidence](phases/phase-00/evidence/main-ci-jobs.json).

Workflow review: `.github/workflows/ci.yml` has only push branches main and feature/buildsphere-v2 plus pull_request. It uses fake model keys and disposable test databases; it builds local images/Compose and runs isolated runtime probes. No deployment job, paid model request or secrets expression was found in reviewed workflow. A V3 branch push alone does **not** match. Do not open a PR merely to trigger these tests; no PR was requested for Phase 0.

Final V3 commit/push/CI verification will be appended after documentation commits. Do not use these base successes as proof for later documentation SHAs, local production isolation or configured external providers. No “CI passed” claim is valid for an absent, pending, skipped, failed or unavailable V3 run.

## Verified publication checkpoint — 2026-12-10T07:31:33.358250+00:00

- Commit: `de6a7bcae42efe01819e57a9341f970dcc00a6b6` — `docs(v3): establish Phase 0 audit specification and migration strategy`.
- `git push --set-upstream origin feature/buildsphere-v3` succeeded. `git ls-remote` confirmed remote V3 SHA exactly equals local HEAD; upstream `origin/feature/buildsphere-v3`, ahead/behind 0/0.
- Remote and local main remain `c66413a575650e04e872781b8c5165a35ada732a`; V2 remains `efc68739f46addb65833e4997012ea4c6cd9aabc`. No PR, merge, force push or protected-branch push occurred.
- Exact-SHA GitHub Actions query returned **0 runs**. No V3 push workflow is configured; this is **NOT APPLICABLE / absent**, not CI success. Run IDs, jobs and URLs for this SHA are therefore not applicable.
- Tracked working tree clean; original three untracked user paths unchanged. Product diff outside docs/buildsphere-v3 is empty. Protected hashes and service cleanup passed. Documentation validation checked 109 local links, all 482 unique requirements/all 16 parts, allowed artifacts and credential patterns with zero errors.
- This checkpoint and the reviewable verification-log changes are recorded in a second documentation commit. Its own hash/remote equality and exact-SHA CI query are supplied by the final chat and ignored local publication record; no file can embed the hash of its own containing commit.

See [publication JSON](phases/phase-00/evidence/publication-checkpoint.json) and [validation](phases/phase-00/evidence/documentation-validation.json).

## Frontend quality policy documentation addendum — 2026-12-10

The mandatory [Frontend Quality Standard](FRONTEND_QUALITY_STANDARD.md), [skill/graphics audit](phases/phase-00/FRONTEND_QUALITY_AUDIT.md), future phase acceptance template and 24 appended traceability requirements were prepared as documentation-only work after checkpoint `713f7d6282b58e7ede5083f3395b8d737c552d64`. [Policy validation](phases/phase-00/evidence/frontend-policy-validation.json) checks structure/links, original ID preservation, protected-file hashes, credential patterns and no product diff. Existing runtime/build/browser results remain the preceding audit's evidence; none was rerun or newly claimed. CI configuration remains unchanged. The addendum commit's exact pushed SHA and CI query are attested in the final chat/local publication record; the absent V3 trigger must not be reported as passed CI.
