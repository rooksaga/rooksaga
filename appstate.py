"""Which apps come with this build, and what an administrator installed, switched on and set up for an organization."""
from apps import official_registry

REGISTRY = official_registry()


def current(db, tenant, key):
    return db.execute("""
        SELECT id AS revision, installed, enabled, settings
        FROM integration_event WHERE tenant=%s AND app_id=%s ORDER BY id DESC LIMIT 1
    """, (tenant, key)).fetchone() or {
        "revision": 0, "installed": False, "enabled": False, "settings": {}}
