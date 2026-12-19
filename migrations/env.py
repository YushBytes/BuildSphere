import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import get_settings
from src.platform.models import Base  # noqa: F401 — imports every model so metadata is complete
import src.boom.models  # noqa: F401 — Boom's tables (Phase 2), same Base/metadata
import src.intelligence.models  # noqa: F401 — Intelligence tables, same Base/metadata
import src.boom.engine.models  # noqa: F401 — Boom task engine tables (Phase 3)
import src.platform.usage.models  # noqa: F401 — usage ledger and budgets (Phase 3)
import src.platform.artifacts.models  # noqa: F401 — artifact registry (Phase 3)
import src.agents.models  # noqa: F401 — Agent Runtime (Phase 4)
import src.project_intel.models  # noqa: F401 — Project Intelligence (Phase 5)
import src.project_intel.preview_models  # noqa: F401 — Private preview
import src.project_intel.testing_models  # noqa: F401 — AI user testing sessions
import src.project_intel.backend_testing_models  # noqa: F401 — Backend testing experiments
import src.project_intel.insights_models  # noqa: F401 — Version-pinned shared Insights
import src.sandbox.models  # noqa: F401 — Assembly Sandbox (Phase 6)
import src.quality.models  # noqa: F401 — Quality Guardian (Phase 7)
import src.recovery.models  # noqa: F401 — Recovery Engine (Phase 8)
import src.delivery.models  # noqa: F401 — Delivery Platform (Phase 9)
import src.platform.auth.models  # noqa: F401 — authentication and sessions (Phase 12)
import src.platform.ratelimit  # noqa: F401 — rate-limit windows (Phase 12)
import src.platform.secrets.models  # noqa: F401 — platform secret metadata (Phase 12)
import src.platform.health  # noqa: F401 — worker heartbeats (Phase 12)
import src.bench.models  # noqa: F401 — BuildSphere Bench (Phase 12)

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# DATABASE_URL from the environment always wins over alembic.ini's
# placeholder — this is what makes `alembic upgrade head` work the same
# way in dev, CI, and production without editing alembic.ini.
_database_url = get_settings().database_url
if _database_url:
    config.set_main_option("sqlalchemy.url", _database_url)

target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
