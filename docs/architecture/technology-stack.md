# Technology stack

| Concern | Technology (pinned in `pyproject.toml`) | Why |
|---|---|---|
| Language | Python 3.12 | Existing codebase; typed with Pydantic and SQLAlchemy 2 |
| HTTP API | FastAPI 0.138, Uvicorn 0.49 | Existing; dependency injection is used for authorization |
| Validation / contracts | Pydantic 2.13 | Request validation and versioned Intelligence contracts; JSON Schema export |
| Database | PostgreSQL 16 (prod/CI), SQLite (default local tests) | Existing; Postgres verified in CI |
| ORM / migrations | SQLAlchemy 2.0.36, Alembic 1.14 | Existing; migrations verified for drift in CI |
| Queue | The `boom_runs` table (compare-and-swap claims) | No extra infrastructure ([`boom-engine.md`](boom-engine.md)) |
| LLM | Google Gemini via `google-genai` 3.7.0, behind `src/llm` | Supported SDK; replaceable adapter ([ADR-003](../decisions/ADR-003-llm-provider-abstraction.md)) |
| Testing | pytest 9.0.3, pytest-mock, httpx | Deterministic LLM doubles; no live calls |
| Lint / format / types | ruff 0.17.6, mypy 2.4.1 | Tiered gates ([ADR-001](../decisions/ADR-001-repository-layout.md)) |
| Containers | Docker, docker-compose | Same image for API, worker and migrations |
| CI | GitHub Actions | Quality, tests (PostgreSQL service + SQLite), Docker build |

Not yet present: a frontend, a secrets manager, observability tooling (metrics and tracing), and a sandbox runtime.
