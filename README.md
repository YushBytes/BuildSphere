# LaunchPad AI — ML Service (Phase 0)

The intent parser, Figma tag classifier, code generator, self-healer, and
business advisor that make up LaunchPad AI's ML sub-service. This is Phase 0:
stabilization and containment of the existing service, not the future
platform (dashboard, orchestration, provisioning, etc. come later).

## Requirements

- Python 3.12 (pinned in `pyproject.toml`; the service is not yet validated on 3.13+)
- A Gemini API key (https://ai.google.dev/)
- Node.js + npx, only if you want to run the optional `prisma validate`
  test locally (`tests/test_prisma_cli_validation.py`) — it's skipped automatically
  if `npx` isn't on `PATH`.

## Setup

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -e ".[dev]"

cp .env.example .env
# then edit .env and set at least GEMINI_API_KEY and API_KEY
```

## Running locally

```bash
python api.py
```

Reads `ENVIRONMENT` from `.env`: anything other than `production` runs
uvicorn with `reload=True`. Set `ENVIRONMENT=production` to disable that
(also enforced automatically inside the Docker image).

All endpoints except `GET /` and `GET /health` require an `X-API-Key` header
matching the `API_KEY` you set in `.env`.

## Running tests

```bash
pytest
```

Tests never call the live Gemini API — the LLM is injected as a fake client
(see `tests/conftest.py`). `pytest` only collects from `tests/`; the
ad-hoc `test_*.py` scripts at the repo root (and `tests/test_parser.py`) are
personal/manual verification scripts that hit the real API and print output —
they are gitignored and intentionally excluded from the real suite.

## Docker

```bash
docker build -t launchpad-ml .
docker run --rm -p 8000:8000 --env-file .env -e ENVIRONMENT=production launchpad-ml
```

## Configuration

All environment variables are documented in `.env.example` and centralized
in `src/config.py`. Nothing else in the codebase should call `os.getenv()`
or `load_dotenv()` directly — import `get_settings()` instead.

## Architecture notes

- **LLM access** goes through `src/llm/` (`LLMClient` interface,
  `GeminiProvider` implementation). `parse_intent`, `classify_tag`, and
  `advise` all accept an optional `llm_client` parameter for testing; in
  production they resolve the shared client via `get_llm_client()`.
- **Filesystem containment**: anything that writes generated or healed
  project files goes through `src/security.py` (`slugify`, `safe_join`),
  which confines all writes to `WORKSPACE_ROOT` (default: `./outputs`) and
  rejects path traversal / absolute paths.
