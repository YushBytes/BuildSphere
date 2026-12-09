# Developer guide

Work on feature/buildsphere-v2 and preserve main. Fetch and inspect before resuming; keep untracked user files and local environments. Never run tests/test_parser.py. Never stage that file, web/AGENTS.md or .taste-skill. Do not force-push, merge, delete the branch or deploy.

Backend entry point is api.py. Domain models and service logic live in src; workflow adapters live in src/workflows. Workers execute durable tasks. Database migrations are additive and run through Alembic. The decision journal migration follows the Copilot-history migration; its unique successor constraint prevents competing revisions from replacing the same entry. Audit metadata stores identifiers, not note text.

The frontend lives in web. Read web/AGENTS.md and the installed Next.js documentation before Next-specific changes. Pages call typed functions in src/lib/api/endpoints.ts through the same-origin authenticated proxy. Keep server credentials outside client bundles. Source and AI responses use private/no-store caching. Heavy editors, scenes and the global Copilot are loaded on demand.

Run npm test, npm run lint, npm run typecheck and npm run build in web. Browser tests require an installed Playwright browser and a free BUILDSPHERE_E2E_PORT. Their API interception uses captured or explicitly isolated test fixtures; it is not a live-backend claim. Run targeted Python paths or explicitly exclude the protected parser when doing broad discovery. Ruff's strict profile and mypy cover new backend code. CI preserves seven jobs including PostgreSQL/SQLite migration checks, integration/security, real gVisor runtime, frontend and operations checks.

Ignored local review launcher and process metadata are in outputs/v2-local-review. Restart only its recorded processes and direct children after a build. The launcher binds API 8022 and web 3022 to loopback and defaults to AI disabled. Do not enable -LiveGemini automatically: the approved live allowance is exhausted. Persistent review data is review-20261209.db and must not be mixed with older workers or workspace roots.

A final release claim requires all checks for the exact final pushed SHA. Consult CI_VERIFICATION_LOG.md rather than treating an earlier green commit as evidence for later edits. Keep the PR draft until personal review; merging requires explicit user approval.
