# Local startup

Use PowerShell 7 from the repository root on feature/buildsphere-v2. Preserve the existing .venv312 environment. The frontend production build must exist (`cd web; npm ci; npm run build` when dependencies/build are missing). The launcher does not install or replace your Python environment.

```powershell
pwsh -NoProfile -File .\scripts\start_buildsphere_v2_review.ps1
```

To restart an instance created by this launcher:

```powershell
pwsh -NoProfile -File .\scripts\start_buildsphere_v2_review.ps1 -Restart
```

The restart verifies recorded process command lines belong to this checkout and review ports/worker before stopping them or their descendants. Unrelated port owners are never stopped. Metadata and logs are under ignored outputs/v2-local-review. A legacy process whose ownership cannot be proven causes an explicit refusal. The database and workspace are preserved.

| Service | Address / mode |
| --- | --- |
| Website | http://127.0.0.1:3022 |
| API | http://127.0.0.1:8022 |
| API health | http://127.0.0.1:8022/health |
| Database | outputs/v2-local-review/review-20261209.db, SQLite |
| Worker | v2-local-review, local polling worker |
| Identity | Explicitly labeled unverified development identity, local review user |
| AI | Disabled by this launcher; genuine saved responses remain available |

The launcher disables dotenv loading, creates a random API key only in child-process environments, runs additive local migrations, ensures the review identity/project exists and waits for API/web readiness. It binds only to loopback. It never deploys or reads the existing Gemini key. Further live verification is not authorized by the exhausted two-request allowance.

The reviewed dataset is an archive of actual tracked source, not the private GitHub importer. Importing that private repository needs separately configured repository credentials. Sandbox execution needs a configured hardened Linux runtime; Windows local review retains clear capability states. See USER_GUIDE.md for the review journey and REAL_REVISION_VERIFICATION.json for actual source evidence.
