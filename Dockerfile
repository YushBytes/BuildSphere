FROM python:3.12-slim

WORKDIR /app

# Install dependencies first for better layer caching
COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY api.py ./
COPY src ./src

RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /app/outputs \
    && chown -R appuser:appuser /app
USER appuser

ENV PORT=8000 \
    ENVIRONMENT=production \
    PYTHONUNBUFFERED=1

EXPOSE 8000

# Production: no --reload, host 0.0.0.0, port from $PORT.
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT}"]
