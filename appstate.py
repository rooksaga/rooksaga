"""Which apps come with this build, and what an administrator installed, switched on and set up for an organization."""
from apps import official_registry

REGISTRY = official_registry()


def having(capability):
    """The apps that can do this, id to module, in the order of the registry."""
    return {k:a for k,a in REGISTRY.items() if capability in a.manifest.get("capabilities",())}


def current(db, tenant, key):
    return db.execute("""
        SELECT id AS revision, installed, enabled, settings
        FROM integration_event WHERE tenant=%s AND app_id=%s ORDER BY id DESC LIMIT 1
    """, (tenant, key)).fetchone() or {
        "revision": 0, "installed": False, "enabled": False, "settings": {}}


def stopped(db, tenant, provider):
    """What agents stopped, as long as nobody switched it on again."""
    found = {}
    for e in db.execute("""SELECT actor,action,connection,reason,recorded_at FROM integration_event WHERE tenant=%s AND app_id=%s
            ORDER BY id DESC LIMIT 100""",(tenant,provider)).fetchall():
        key = e["connection"]
        if key not in found and e["action"] in ("pause","disable","resume","enable","connect","install"):
            found[key] = e if e["actor"].startswith("agent:") and e["action"] in ("pause","disable") else None
    return {k:v for k,v in found.items() if v}
