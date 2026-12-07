# CI run and failure analysis

## Run under review

- Run: [47761782770](https://github.com/YushBytes/BuildSphere/actions/runs/47761782770)
- Commit: `8edef64981c8387ba6cec111826f8ce9636c8696`
- Workflow: `CI`, triggered by push to `main`

Six of seven jobs passed. The combined Python 3.12, PostgreSQL 16 and SQLite job failed in its SQLite suite: `1 failed, 1020 passed, 24 skipped`. The PostgreSQL suite passed. The failed test was `tests/security/test_production_controls.py::test_per_user_limits_answer_429_with_retry_after`.

## Root cause and correction

The rate limiter uses UTC fixed one-minute windows. The route test issued seven sequential requests against the real clock. On the failing run, one request crossed a minute boundary, so it correctly entered the next window and returned 200 instead of 429. This was test timing nondeterminism; limiter behavior and limits were correct.

The test now freezes only the limiter clock at a fixed instant, keeping all requests in one window. Its five-success/two-rate-limited expectations and `Retry-After` assertion remain unchanged. The existing window rollover test continues to exercise a new minute explicitly.

Focused local verification passed both the corrected route test and the window rollover test (`2 passed`). Follow-up [Actions run 47766326490](https://github.com/YushBytes/BuildSphere/actions/runs/47766326490), on commit `9b060739c9014f9cb18d2eca8081535eb25aebc9`, passed all seven jobs on its latest attempt.

The first attempt passed PostgreSQL and six total jobs, then was cancelled during SQLite without a test failure. GitHub Actions' rerun-failed-jobs operation retried the Python job, and both PostgreSQL and SQLite completed successfully. No tests were skipped or weakened to obtain the result.

## Other jobs

All seven jobs passed on the latest attempt: `quality`, `frontend`, `test`, `integration`, `bench-ops`, `sandbox-real`, and `docker`. They cover lint/type/security checks, frontend build and E2E, PostgreSQL and SQLite tests, cross-database integration, production operations/backup checks, real gVisor sandbox checks, and Compose plus live browser E2E. See the Actions run for exact steps and logs.
