from src.platform.registry.catalog import PLUGIN_BLUEPRINTS
from src.platform.registry import load_plugin_definitions
from src.platform.services.plugins import sync_registry
from src.platform.repositories import plugins as plugins_repo


def test_load_plugin_definitions_covers_every_blueprint():
    definitions = load_plugin_definitions()
    slugs = {d.slug for d in definitions}
    assert slugs == set(PLUGIN_BLUEPRINTS.keys())


def test_plugin_definition_carries_blueprint_data():
    definitions = {d.slug: d for d in load_plugin_definitions()}
    booking = definitions["booking"]
    assert booking.db_tables == PLUGIN_BLUEPRINTS["booking"]["db_tables"]
    assert booking.api_routes == PLUGIN_BLUEPRINTS["booking"]["api_routes"]
    # Reserved for later phases — Phase 1 never populates these.
    assert booking.environment_requirements == {}
    assert booking.provisioning_metadata == {}


def test_sync_registry_persists_all_plugins(db):
    plugins = sync_registry(db)
    assert len(plugins) == len(PLUGIN_BLUEPRINTS)
    assert {p.slug for p in plugins} == set(PLUGIN_BLUEPRINTS.keys())


def test_sync_registry_is_idempotent(db):
    sync_registry(db)
    sync_registry(db)
    assert len(plugins_repo.list_all(db)) == len(PLUGIN_BLUEPRINTS)


def test_sync_registry_manifest_contains_db_tables(db):
    sync_registry(db)
    google_auth = plugins_repo.get_by_slug(db, "google_auth")
    assert "users" in google_auth.manifest["db_tables"]
