# CI verification log

Historical original-audit checkpoint, 2026-12-10: exact run metadata and jobs were read through GitHub CLI APIs after fetch, and CI was unchanged at that time. The final-correction section below supersedes that trigger status with the explicitly authorized one-line V3 addition.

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

## Authorized Phase 0 final corrections — 2026-12-10

Explicit final-correction authorization supersedes the original no-CI-change restriction. All workflow files were inspected: only `.github/workflows/ci.yml` exists. The sole edit appends `feature/buildsphere-v3` to push branches; main/V2/pull_request triggers, all seven jobs, assertions, timeouts and security checks remain unchanged. `contents: read`; no secrets expressions or deployment/paid-model job found. Tests retain pyproject's explicit parser exclusion; the protected parser file is untracked and absent from the remote checkout. Existing gVisor jobs execute trusted checked-in probes in disposable hosted workers, not arbitrary imported applications; fake deployment/repository providers do not deploy or write to real external repositories. [Safety review](phases/phase-00/evidence/correction-safety-review.json).

Correction commit `ee6b5200d2946e0ba2d7746493966fe89da92ebe` — `ci: enable existing verification on buildsphere v3` — was pushed successfully and triggered [run 48498465249](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249) on push / feature/buildsphere-v3. Exact returned head_sha matches. Verified at **2026-12-10T07:56:33.020975+00:00**: **in_progress / pending**. No pending job is reported passed.

| Job | ID | Status | Conclusion | URL |
|---|---|---|---|---|
| BuildSphere Bench, backup/restore, performance and production-config checks (PostgreSQL 16 + SQLite) | 148986541906 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986541906) |
| Cross-system integration and security (lifecycle, tenant isolation, failures; PostgreSQL 16 + SQL... | 148986541942 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986541942) |
| Lint, types, dependency audit | 148986541969 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986541969) |
| Frontend (lint, types, unit/component/integration tests, production build, audit, end-to-end) | 148986542024 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986542024) |
| Assembly Sandbox + Quality Guardian + Recovery Engine + Delivery builds on a real runtime (gVisor... | 148986542045 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986542045) |
| Tests (Python 3.12, PostgreSQL 16 + SQLite) | 148986542113 | in_progress | pending | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986542113) |
| Docker image build + compose integration (agents, project intelligence, sandbox, quality, recover... | 148986542205 | completed | success | [job](https://github.com/YushBytes/BuildSphere/actions/runs/48498465249/job/148986542205) |


Raw sanitized [exact-commit CI checkpoint](phases/phase-00/evidence/v3-correction-ci-checkpoint.json). This checkpoint tests the one-line CI-enabling commit. The following policy/hardware/report documentation commit is a separate SHA and will trigger its own run. If it is pushed before this earlier run finishes, the preserved cancel-in-progress policy may cancel the earlier run; its last recorded partial results are historical observations, never proof of a successful full run. Its own SHA cannot be embedded in its containing commit; final chat and ignored local publication record must independently attest its exact remote SHA, run ID and all job conclusions. Do not substitute this earlier run for that final follow-up. Current branch runs are publicly inspectable in [V3 CI history](https://github.com/YushBytes/BuildSphere/actions/workflows/ci.yml?query=branch%3Afeature%2Fbuildsphere-v3). Historical zero-run records above remain correct for their older SHAs, not current trigger configuration. No third report-only commit is required merely to restate an already externally verified final run.

## Verified correction SHA and retained frontend finding

At 2026-12-10T08:19:25.878350+00:00, exact tested SHA `7979a18870bf1bf72f1b6085be6c71f6e11f5dd9` completed [run 48500168104](https://github.com/YushBytes/BuildSphere/actions/runs/48500168104), attempt 2, **success**. All seven required job conclusions are successful. The first attempt had six successful jobs and one failed frontend job. A single requested frontend-job rerun at the identical SHA succeeded; the E2E summary was **53 passed, 1 flaky, 2 skipped**, with 94 frontend unit tests also passing. All original assertions, retries, thresholds and jobs remained unchanged.

The flaky case is mobile `configured sign-in remains accessible in both themes without development identity` (`web/e2e/app.spec.ts:147`). It measured 4.31:1 contrast for `div[data-enter="true"] > p`, below 4.5:1, foreground #66766a/background #f2f3ed. Entry-animation opacity is a hypothesis, not a verified cause. A bounded local fixture-based observation saw a running entry animation but no initial/settled axe violation; it did not reproduce the CI failure. No frontend or test fix was implemented. Preserve [R-31](phases/phase-00/RISK_REGISTER.md) as unresolved; retry success does not prove stable compliance.

[Tested-SHA job attempts](phases/phase-00/evidence/v3-tested-correction-result.json) and [sanitized finding](phases/phase-00/evidence/frontend-contrast-finding.json) retain the failed and successful evidence. The earlier CI-enabling run 48498465249 at ee6b520 was cancelled by unchanged concurrency after the documentation push; it is not successful-run proof. This new finding-record commit is documentation-only and a different SHA; final chat/local attestation must independently verify its remote HEAD, policy blob and actual CI jobs. Do not inherit the 7979a18 result. No further report-only commit is needed unless a new material finding requires documentation.


## Owner-authorized accessibility repair follow-up

The owner authorized correcting the current sign-in contrast blocker after failed final-SHA CI. [Repair evidence and acceptance checklist](phases/phase-00/ACCESSIBILITY_REPAIR.md) supersede the earlier unresolved R-31 checkpoint: opacity interpolation was removed while translation and reduced-motion behavior remain. Local deterministic red/green checks passed after repair; exact final committed SHA requires independent hosted CI. This scoped exception does not start Phase 1 or grant final visual approval. Earlier baseline/failure records remain historical.


## Phase 1 shared intelligence

Phase 1 uses the existing seven jobs and V3 push trigger. Record exact final commit conclusions separately from this pre-push checkpoint. [Verification report](phases/phase-01/TEST_REPORT.md)


## Phase 2 Observatory

Phase 2 retains the existing trigger and jobs. The final exact local and remote SHA and hosted conclusions are verified in the publication receipt after push. [Phase 2 test record](phases/phase-02/TEST_REPORT.md)


## Phase 5 acquisition and structured source analysis

The final Phase 5 publication retains all seven existing CI jobs. Local checks and evidence are recorded in [Phase 5 verification](phases/phase-05/TEST_REPORT.md). This is a pre-publication record: after the final commit, independently verify the exact remote V3 SHA and every hosted job. Record the resulting SHA, run URL and conclusions in the post-publication delivery receipt/final handoff; earlier Phase 4 or intermediate results do not establish this gate. No report-only commit is required merely to restate the externally verified final run.
