# Curated Quality Guardian tool image (Phase 7, ADR-016).
#
# The base is the same digest-pinned Python image as the Assembly Sandbox default. Tools are pinned and
# installed at IMAGE BUILD time: sandbox jobs never install anything and never have network access.
# Operators push the built image to their registry and configure it BY DIGEST:
#   SANDBOX_IMAGES='{"python-3.12": "python@sha256:...", "python-quality-3.12": "<registry>/bs-quality@sha256:..."}'
#   QUALITY_TOOL_IMAGE=python-quality-3.12
FROM python@sha256:aa943ce411423c7582288f18707ff66eddcbaeb510502d747a72aeb34f30d159

RUN pip install --no-cache-dir --disable-pip-version-check \
        pytest==9.0.3 \
        ruff==0.17.6 \
        mypy==2.4.1 \
        alembic==1.14.0 \
        sqlalchemy==2.0.36 \
    && python -m pytest --version && ruff --version && python -m mypy --version && python -c "import alembic"

# Jobs run as uid 65534 with a read-only root filesystem; nothing here needs to be writable.
