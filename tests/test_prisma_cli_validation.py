"""
Runs the real `prisma validate` CLI against generated schemas.

This is the strongest proof that generate_prisma_schema() produces valid
Prisma syntax — string-level checks in test_code_generation.py catch the
specific double-brace bug, but this test asks Prisma itself.

Skipped automatically when Node/npx isn't available in the environment,
since Phase 0 must not make Prisma CLI a hard requirement for this
Python service.
"""
import os
import shutil
import subprocess

import pytest

from src.code_generator.generator import generate_prisma_schema
from src.code_generator.templates import PRISMA_MODEL_TEMPLATES

NPX = shutil.which("npx")

pytestmark = pytest.mark.skipif(NPX is None, reason="npx/Node not available in this environment")


def test_full_schema_passes_prisma_validate(tmp_path):
    manifest = {"db_tables": list(PRISMA_MODEL_TEMPLATES.keys())}
    schema = generate_prisma_schema(manifest)

    (tmp_path / "schema.prisma").write_text(schema, encoding="utf-8")

    # Prisma resolves env("DATABASE_URL") from the real process environment
    # before it falls back to a local .env file — so the platform test
    # suite's own DATABASE_URL (a sqlite:// URL for the platform's disposable
    # test database, unrelated to this generated Prisma schema) would
    # otherwise leak in here and break validation. Give this subprocess its
    # own explicit, correct value instead of relying on dotenv fallback.
    child_env = {**os.environ, "DATABASE_URL": "postgresql://user:pass@localhost:5432/db"}

    result = subprocess.run(
        [NPX, "--yes", "prisma@5", "validate", "--schema=./schema.prisma"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        shell=(shutil.os.name == "nt"),
        env=child_env,
    )

    assert result.returncode == 0, f"prisma validate failed:\n{result.stdout}\n{result.stderr}"
