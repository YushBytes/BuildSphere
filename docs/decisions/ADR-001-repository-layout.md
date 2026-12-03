# ADR-001: Keep the `src/` package layout; organize documentation, contracts and infrastructure around it

- **Status:** Accepted (2026-12-03)
- **Context:** Phase 2 planning proposed a target layout (`backend/app/...`, `frontend/`, `packages/`, `infrastructure/`). The existing code lives in a flat `src/` package (`src.platform`, `src.boom`, `src.intelligence`, `src.llm`, plus the original AI modules), imported as `src.*` by the API, Alembic `env.py`, the Dockerfile, tests and every module.

## Decision

1. **Keep `src/` as the backend package.** Moving it to `backend/app` would rewrite every import, the Alembic environment, the Docker build and all tests, for no functional gain and with real regression risk. The internal boundaries the target layout aims for already exist as packages:
   - `src/platform/` — persistence, services, repositories, platform API;
   - `src/boom/` — orchestration engine;
   - `src/intelligence/` — BuildSphere Intelligence;
   - `src/llm/` — provider integrations.
2. **Adopt the parts of the target layout that add value now:**
   - `docs/{architecture,api,decisions,phases,roadmap,security}/`;
   - `packages/contracts/` for published, language-neutral contract schemas (JSON Schema);
   - `docker-compose.yml` at the root; `scripts/` for developer scripts.
3. **No empty directories.** `frontend/` and `infrastructure/deployment/` are created when there is something to put in them. There is no frontend yet.
4. **Code quality gates are tiered:** the whole repository passes a baseline lint (pyflakes + syntax). New code (Intelligence, the LLM layer, their tests and scripts) also passes a strict profile (`ruff-strict.toml`), the formatter and mypy. Legacy modules are not mass-reformatted, to keep `git blame` useful and diffs reviewable.

## Consequences

- No import churn; history and blame stay intact.
- A future move to `backend/` remains possible as one mechanical change if a second backend package appears.
- New modules follow the same package-per-domain convention.
