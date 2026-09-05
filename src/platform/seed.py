"""
Development seed: registers the known plugin catalog (from PLUGIN_BLUEPRINTS)
into the platform_plugins table.

Seeds ONLY non-secret product/plugin metadata — no users, no passwords, no
credentials, no API keys. Safe to run repeatedly: `sync_registry()` upserts
by slug, so re-running just refreshes definitions instead of duplicating them.

Usage:
    python -m src.platform.seed
"""
from src.platform.database import get_session_factory
from src.platform.services.plugins import sync_registry


def main() -> None:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        plugins = sync_registry(db)
        print(f"Seeded {len(plugins)} plugin(s):")
        for plugin in plugins:
            print(f"  - {plugin.slug} (v{plugin.version}, category={plugin.category})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
