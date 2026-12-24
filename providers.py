"""Every source that discovery can read. A new one is added here, and nowhere else by name."""
from apps import adguard, ansible, node64, npm, pihole, proxmox, snmp, traefik, unifi, uptimekuma

APPS = {app.manifest["id"]:app for app in (node64, proxmox, unifi, snmp, ansible, uptimekuma, pihole, adguard, npm, traefik)}
LABELS = {key:getattr(app,"LABEL",app.manifest["name"]) for key,app in APPS.items()}
# What a record is about, in the words of its app. The application goes by this word and not by the name of a source.
KINDS = ("website","name","watched")
ABOUT = {source:rule["what"] for app in APPS.values() for source,rule in app.manifest["discovery"].items() if "what" in rule}
WEBSITES, NAMES, WATCHED = (frozenset(s for s,what in ABOUT.items() if what == kind) for kind in KINDS)
# Which source knows an attribute best, for items of a class. Empty stands for every class.
LEADS = (("Storage system",frozenset(snmp.LEADS),"SNMP"), ("Connected device",frozenset(snmp.LEADS),"SNMP"), ("Compute",frozenset(proxmox.PRIMARY),"Proxmox"), ("Network device",frozenset(unifi.LEADS),"UniFi"),
         ("Network segment",frozenset(unifi.NETWORK),"UniFi"), ("",frozenset(ansible.LEADS),"Ansible"))


def leader(lineage, field):
    return next((label for cls,fields,label in LEADS if field in fields and (not cls or cls in lineage)),"Manual")


def connections(provider):
    """Names of the saved connections. A source that has just one has no name for it."""
    app = APPS[provider]
    return app.connections() if hasattr(app,"connections") else {"":{}}


def feeders(db, tenant):
    """What the Discovery page can offer, connected or not."""
    from integrations import current
    result = []
    for key in APPS:
        on = current(db,tenant,key)["enabled"]
        names = [n for n,c in connections(key).items() if not c.get("paused")] if on else []
        result += [dict(provider=key,title=LABELS[key]+(" · "+n if n else ""),connection=n,ready=True) for n in names]
        if not names:
            result.append(dict(provider=key,title=LABELS[key],connection="",ready=False))
    return result
