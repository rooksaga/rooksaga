"""Which copies a Proxmox Backup Server holds, and whether they were checked. GET requests to three paths, nothing else."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import median

from apps.saved import Told
from apps.web import Web, certificate, fingerprint, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
LABEL, THING = manifest["name"], "backup server"
WRONG = "Check the address, the short name, the token ID and the secret. A token ID looks like reader@pbs!inventory."
REMOVED = "Delete the token in Proxmox Backup Server too."
STORES = "/api2/json/admin/datastore"
# How the server calls a kind of copy, and how a virtual machine or container is called elsewhere. A host has a name and no number.
KINDS = {"vm":"qemu","ct":"lxc","host":""}
RECENT = 8         # So many of the last copies say how often one is made.

web = Web(manifest,STORES+r"(?:/[A-Za-z0-9._-]{1,80}/(?:snapshots|namespace))?")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget = web.conflict, web.save_key, web.pause, web.forget


def validate(values):
    # Copied from the server, both often come with the quotes around them. Neither can hold one.
    settings = web.validate(dict(values,**{k:values[k].strip().strip("\"'“”‘’") for k in ("token","secret")}))
    if not re.fullmatch(r"[^\s@!:]+@[A-Za-z0-9._-]+![A-Za-z0-9._-]+",settings["token"]) or ":" in settings["secret"]:
        raise ValueError()
    return settings


def moment(seconds):
    return datetime.fromtimestamp(int(seconds),timezone.utc).isoformat()


def machines(store, space, rows):
    """The copies of one place, by machine. A machine that was renamed keeps its number. Two machines at the same time are two."""
    groups = {}
    for r in rows:
        kind, number = r["backup-type"], text(r["backup-id"])
        if kind in KINDS and number:
            groups.setdefault((kind,number),{}).setdefault(text(r.get("comment")),[]).append(r)
    found = []
    for (kind,number),names in groups.items():
        times = {n:sorted(int(r["backup-time"]) for r in rs) for n,rs in names.items()}
        now = max(times,key=lambda n:times[n][-1])
        for name,at in times.items():
            if name != now and at[-1] < times[now][0]:
                continue
            checks = sorted((int(r["backup-time"]),r["verification"].get("state")) for r in names[name] if isinstance(r.get("verification"),dict))
            gaps = [b-a for a,b in zip(at[-RECENT:],at[-RECENT:][1:])] if len(at) > 2 else []
            found.append(dict(copy="/".join((store,space,kind,number,name)),store=store+("/"+space if space else ""),guest_type=KINDS[kind],number=number if KINDS[kind] else "",name=name if KINDS[kind] else number,
                              last=moment(at[-1]),first=moment(at[0]),count=len(at),every=max(1,round(median(gaps)/3600)) if gaps else None,
                              checked=dict(copy=moment(checks[-1][0]),worked=checks[-1][1] == "ok") if checks else None))
    return found


def copies(settings):
    """Every machine with its copies, and the places on the server that cannot be read at the moment."""
    found, closed = [], []
    with web.opened(settings,timeout=20,headers={"Authorization":f"PBSAPIToken={settings['token']}:{settings['secret']}"}) as ask:
        stores = ask(STORES)["data"]
        if not stores:
            raise Told("The token is right, but it may see no datastore. Give it the role Audit for the path /datastore.")
        for s in stores:
            name = s["store"]
            if s.get("mount-status") == "notmounted" or "offline" in str(s.get("maintenance","")):
                closed.append(name)
                continue
            spaces = [text(n["ns"]) for n in ask(f"{STORES}/{name}/namespace")["data"]] or [""]
            for space in spaces:
                found += machines(name,space,ask(f"{STORES}/{name}/snapshots",params=dict(ns=space) if space else {})["data"])
    return found, closed


def discover(settings):
    """To test a connection. No copy becomes a CI."""
    rows, closed = copies(settings)
    return [dict(ref=r["copy"],name=r["name"]) for r in rows], {"Machines with a copy":str(len(rows)),**({"Datastores that are closed now":str(len(closed))} if closed else {})}


def welcome(rows):
    return f"Connected. It holds copies of {len(rows)} machine{'' if len(rows) == 1 else 's'}. See them under Inventory, Backups."


def test_connection(settings):
    return web.test(discover)
