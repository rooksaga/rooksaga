"""Which machines one kind of source knows and another does not. Shown, never corrected by itself."""
from fastapi import Depends, HTTPException

from core import dots
from core.appstate import current, having
from core.rights import manager
from core.inventory import lifecycle, parents, snapshot
from leaving import watched
from core.providers import WATCHED

RUNS = {"pve_nodes","pve_qemu","pve_lxc","unifi_clients","snmp_storage","snmp_network","snmp_devices"} | WATCHED
USED = ("active","phasing-out")
# The app that reads the repository of the automation.
APP = next(iter(having("repository.read")))


def compare(state, automation, waiting=(), told=()):
    """Machines in use without automation or monitoring, and what only the automation knows."""
    by = {}
    for ref,link in state["link"].items():
        if link.get("target") in state["item"] and ref in state["source"]:
            by.setdefault(link["target"],set()).add(state["source"][ref].get("source"))
    machines = {k:i for k,i in state["item"].items() if lifecycle(i) in USED and "Compute" in parents(state["class"],i["category"])}
    seen = watched(state,told)

    def rows(keys):
        return sorted((dict(item=k,name=machines[k]["name"],use=machines[k].get("care",{}).get("use","")) for k in keys),key=lambda r:(r["use"] in ("test","development"),r["name"].casefold()))
    result = []
    # Without any record of a kind everything would be missing. That says nothing about a single machine.
    if automation and (waiting or any("ansible_hosts" in s for s in by.values())):
        result.append(dict(what="unmanaged",title="Not managed by automation",text="Nobody can build these again from the automation. For some that is fine.",
                           rows=rows(k for k in machines if "ansible_hosts" not in by.get(k,())),of=len(machines)))
        only = rows(k for k in machines if "ansible_hosts" in by.get(k,()) and not by[k] & RUNS)
        result.append(dict(what="only",title="Only the automation knows them",text="No other source reports these. They may be gone, or a source is not connected.",
                           rows=only+[dict(item=None,name=f["name"],use="",ref=f["ref"]) for f in waiting],of=len(machines)))
    if seen:
        result.append(dict(what="unwatched",title="Not watched by monitoring",text="If one of these fails, no tool tells you.",rows=rows(k for k in machines if k not in seen),of=len(machines)))
    return [r for r in result if r["rows"]]


def register(app, identity, connect):
    @app.get("/inventory/compared")
    def show(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        from core.findings import waiting
        with connect() as db:
            state, on = snapshot(db,user.tenant), current(db,user.tenant,APP)["enabled"]
            return dict(parts=compare(state,on,waiting(db,user.tenant,state,APP,"") if on else (),dots.having(dots.stored(db,user.tenant),"watched_as")),automation=APP)
