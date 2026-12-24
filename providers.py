"""Every source that discovery can read. A new one is added here, and nowhere else by name."""
from apps import ansible, node64, proxmox, snmp, unifi

APPS = {"node64":node64, "proxmox":proxmox, "unifi":unifi, "snmp":snmp, "ansible":ansible}
LABELS = {"node64":"Node64", "proxmox":"Proxmox", "unifi":"UniFi", "snmp":"SNMP", "ansible":"Ansible"}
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
