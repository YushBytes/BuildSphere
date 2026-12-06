# Pinned by digest (the same curated image as the sandbox's python-3.12): reproducible builds, no silent base changes.
FROM python@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159

WORKDIR /app

# Install dependencies first for better layer caching
COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY api.py alembic.ini ./
COPY migrations ./migrations
COPY src ./src

RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /app/outputs \
    && chown -R appuser:appuser /app
USER appuser

ENV PORT=8000 \
    ENVIRONMENT=production \
    PYTHONUNBUFFERED=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health/live', timeout=4)"

# Production: no --reload, host 0.0.0.0, port from $PORT.
# The same image runs migrations (`alembic upgrade head`) and the Boom worker
# (`python -m src.workflows.worker`); see docker-compose.yml.
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT}"]
