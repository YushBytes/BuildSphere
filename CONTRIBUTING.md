# Contributing to BuildSphere

## Workflow: `main` only

This repository develops directly on `main` ([ADR-002](docs/decisions/ADR-002-main-only-workflow.md)):

- no feature branches and no pull requests;
- **every push must leave `main` working**, so run the checks below first;
- never force-push, rebase published commits, or squash existing history. Fix mistakes forward with a new commit.

## Setup

```bash
python -m venv .venv312            # Python 3.12
.venv312/Scripts/activate          # Windows (PowerShell: .venv312\Scripts\Activate.ps1)
# source .venv312/bin/activate     # macOS/Linux
pip install -e ".[dev]"
cp .env.example .env               # fill in values; never commit .env
```

The ordinary test suite needs **no** LLM key and **no** database server.

## Checks to run before every push

```bash
pytest -q -rs                                                   # full suite (SQLite)
ruff check .                                                    # repository baseline
ruff check --config ruff-strict.toml src/intelligence src/llm tests/intelligence tests/test_llm_providers.py src/boom/specification_intake.py scripts
ruff format --check src/intelligence src/llm tests/intelligence tests/test_llm_providers.py src/boom/specification_intake.py scripts
mypy
```

If you changed models or migrations, also run against a **disposable** PostgreSQL. The platform fixtures drop all tables, so never point these at a real database:

```bash
docker run -d --rm --name bs-pg -e POSTGRES_PASSWORD=pw -p 127.0.0.1:55432:5432 postgres:16
# create databases bs_suite, bs_integration and bs_alembic, then:
DATABASE_URL=postgresql+psycopg2://postgres:pw@127.0.0.1:55432/bs_alembic alembic upgrade head
DATABASE_URL=... alembic check && DATABASE_URL=... alembic downgrade base && DATABASE_URL=... alembic upgrade head
BUILDSPHERE_TEST_DATABASE_URL=postgresql+psycopg2://postgres:pw@127.0.0.1:55432/bs_suite \
TEST_DATABASE_URL=postgresql+psycopg2://postgres:pw@127.0.0.1:55432/bs_integration pytest -q -rs
```

If you changed `src/intelligence/contracts/`, regenerate the published schema with `python scripts/export_contracts.py` and commit it. A test fails on drift.

CI (`.github/workflows/ci.yml`) repeats all of this, plus `pip-audit` and a Docker build.

## Conventions

- **Layering:** routes → services → repositories. No business logic in routes, and no SQL outside repositories.
- **Contracts:** Intelligence artifacts are Pydantic models in `src/intelligence/contracts/`. Boom imports only that package, Intelligence never imports Boom, and contracts never import persistence. Tests enforce all three.
- **LLM access** only through `src/llm` (`LLMClient`). Never import a provider SDK from business code. Tests use deterministic doubles; **never make live provider calls in tests**.
- **Database:** every schema change is an Alembic migration that passes `alembic check`. Use string columns validated by contracts rather than DB enums for evolving vocabularies.
- **Security:** validate external input with explicit limits. Never log or return raw model output, prompts or secrets. File writes go through `src/security.py`.
- **New code** passes the strict ruff profile, the formatter and mypy. Legacy modules are held to the baseline ([ADR-001](docs/decisions/ADR-001-repository-layout.md)).
- **Never commit:** `.env`, credentials, virtual environments, local databases, logs, `outputs/`. A local `tests/test_parser.py` (it makes live Gemini calls) is ignored and must not be run casually.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/): `feat(scope): …`, `fix(scope): …`, `test(scope): …`, `refactor(scope): …`, `docs(scope): …`, `chore(scope): …`, `ci: …`.

One coherent, tested deliverable per commit. The body explains the root cause for fixes and the evidence for claims.

## Documentation

Update `docs/` together with the code: architecture, API (`docs/api/`), decisions (`docs/decisions/ADR-*.md` for non-obvious choices), and phase status. Document what is implemented and verified, never aspirations.
