# Repository audit

## Verified starting state

- Root: `C:/Users/ayush/OneDrive/Desktop/Projects/launchpad-ml`.
- Remote: `https://github.com/YushBytes/BuildSphere.git` (fetch and push, no embedded credentials).
- Original branch / HEAD: `feature/buildsphere-v2` / `efc68739f46addb65833e4997012ea4c6cd9aabc`.
- Main: `c66413a575650e04e872781b8c5165a35ada732a`. V2 is 19 commits ahead and 0 behind. One worktree; no tags.
- Original staged and tracked unstaged changes: none. Untracked: `.taste-skill/`, `tests/test_parser.py`, `web/AGENTS.md`.
- Applicable instructions read: `web/AGENTS.md`, CONTRIBUTING, project configuration and relevant Playwright skill. No ancestor AGENTS file was found in checked ancestor locations; repository search found only web/AGENTS.
- Remote fetch and GitHub CLI access succeeded with network access outside the restricted shell. Read-only PR and CI APIs were queried. [Branch comparison](BRANCH_COMPARISON.md) records exact evidence.

## Scope and method

Checklist: verify Git/safety → inspect current source and legacy reports → inventory modules/APIs/models/routes → examine test imports and side effects → run offline baseline → inspect hardware/local models → verify safe local runtime and browser → consolidate all approved requirements → document reuse/risks/migration → validate documentation/protected files → commit/push only V3 → query exact pushed SHA CI → stop before Phase 1.

Static inventory found 256 Python source files, 79 mapped table declarations, 35 frontend pages and 226 OpenAPI operations. These are inventory counts, not completed features or coverage percentages. 18 Alembic revision files exist, with V2 Copilot and decision-journal additions. See [system inventory](SYSTEM_INVENTORY.md), [API inventory](API_INVENTORY.md), [frontend](FRONTEND_AUDIT.md), [backend](BACKEND_AUDIT.md), [AI](AI_CAPABILITY_AUDIT.md), [database/auth](DATABASE_AND_AUTH_AUDIT.md) and [security](SECURITY_AUDIT.md).

Historical final-completion and V2 reports were inspected but not reused as new test results. A historical claim that no web Dockerfile existed is superseded by current `web/Dockerfile` and V2 commit `f004bd6`. Historical local permission failures and scripted benchmark issues must be compared with the new baseline, not assumed fixed.

## Main findings

Useful engineering foundations already exist: deterministic repository analysis, versioned blobs, evidence graphs, metering, job leases and tenant checks. The current product still exposes organizational and autonomous engineering workflows. A new skin would not satisfy V3. Retain infrastructure selectively while replacing product entry/navigation, adding account-level context, provenance and genuinely observed validation evidence.

Confirmed gaps: private import is a 501 response; only Gemini and a development fake are selected by the LLM factory; no live deployment provider is returned; current permissions policy blocks microphone access; JS/TS/SQL analysis is heuristic. Existing code-city visuals are source-driven but do not implement the three approved V3 modes. See risks and [Phase 1 prerequisites](PHASE_01_PREREQUISITES.md).

## Safety and limits

Protected-file baseline hashed 10,985 files across `.venv312`, `.taste-skill`, parser test and web/AGENTS. Python environment execution uses `-B`/`PYTHONDONTWRITEBYTECODE=1`; no package installation, deletion or rebuild was performed. Only documentation and sanitized screenshots are eligible for commit. Audit scripts, databases and raw logs stay under ignored `outputs/phase00-audit/`. Final protection and Git records appear in [completion](COMPLETION_REPORT.md).

No Phase 1 production code, product feature, CI configuration change, schema change, public deployment, live external AI request or untrusted application execution is authorized or performed. SQLite runtime migrations target newly created audit files only. Full production security, model quality and device-level graphics capacity remain outside verified evidence.
