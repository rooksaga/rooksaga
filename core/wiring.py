"""What is plugged into what. A source reports it, a person confirms it, and only then it is a connection.

Connected devices that match no item are shown in the preview. Nothing about them is saved, unless a person adds one."""
import re
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import findings
from apps.kit import digest
from core.reconcile import LINK_ONLY, candidates, steady
from core.providers import APPS
from core import appstate
from core.rights import manager

# Only machines and network devices can sit on a port. A website or a service with the same address does not.
ON_A_PORT = {"Compute", "Network"}
NOT_A_DEVICE = {"Network segment", "IP address"}
BEHIND_A_HOST = {"Virtual machine", "Container"}
MOST = 500


# The first half of a network address says who made the card. These are made by programs that run virtual machines.
VIRTUAL = {"bc2411","525400","005056","000c29","080027","00155d"}


def cable(mac):
    return digest(["wired",mac])


def plain_name(client):
    """Without the end of the address that some sources add, and empty if the name is nothing but an address."""
    mac = re.sub("[^0-9a-f]","",client["mac"].casefold())
    name = re.sub(r"\s+[0-9a-f]{2}:[0-9a-f]{2}$","",client["name"],flags=re.I).strip()
    return "" if re.sub("[-:.]","",name.casefold()) == mac else name


def mark(rows):
    """A name for each suggestion, so that a decision fits exactly what was shown."""
    return [dict(row,id=digest([row["guest"],row["host"],row["name"],row["ports"],row["previous"]])) for row in rows]


def refused(state, p):
    """A person said that this connection is not right. It is asked again only if they take that back."""
    return any(e.get("refused") and not e["active"] and (e["subject"],e["label"],e["target"]) == (p["guest"],p["name"],p["host"]) for e in state["relation"].values())


def wanted(state, rows):
    left = {p["id"] for p in rows if refused(state,p)}
    return [p for p in rows if p["id"] not in left], [p for p in rows if p["id"] in left]


def suggest(state, index, proposals, uplinks, ports, wired):
    """Suggested connections between accepted items, and what else is plugged in."""
    from core.inventory import parents, retired
    by_ref = {r["ref"]:r for r in proposals}
    ready = {ref:r["linked"] for ref,r in by_ref.items() if r["source"] not in LINK_ONLY and steady(state,r) and not retired(state,r["linked"])}
    kind = {}
    for ref,item in ready.items():
        kind.setdefault(by_ref[ref]["source"],set()).add(item)
    own = set().union(*kind.values()) if kind else set()
    edges = {}
    for edge in state["relation"].values():
        if edge["active"] and edge["name"] == "depends-on":
            edges.setdefault(edge["subject"],{})[edge["target"]] = edge
    hosted = {edge["subject"] for edge in state["relation"].values() if edge["active"] and edge["name"] == "runs-on"}
    placements = []

    def compare(item, reported, why, sure=True):
        """reported: the source's record of the other side, and the ports named for it."""
        for source in sorted({by_ref[ref]["source"] for ref in reported}):
            wanted = {}
            for ref,on in reported.items():
                if by_ref[ref]["source"] == source and ready.get(ref) not in (None,item):
                    wanted.setdefault(ready[ref],set()).update(on)
            known = edges.get(item,{})
            # An item can depend on other things too. Only the same kind of thing from this source is a contradiction.
            previous = sorted(t for t in known if t in kind.get(source,()) and t not in wanted)
            for above,on in sorted(wanted.items()):
                before = known[above].get("ports",[]) if above in known else []
                if above not in known or on and sorted(on) != before:
                    placements.append(dict(guest=item,host=above,name="depends on",ports=sorted(on),was=before,
                                           previous=[] if above in known else previous,why=why,sure=sure))

    for ref,item in sorted(ready.items()):
        if uplinks.get(ref) in by_ref:
            compare(item,{uplinks[ref]:ports.get(ref) or []},"Uplink")

    def fits(client):
        found = {}
        for key,why in candidates(index,client["name"],dict(mac=client["mac"],address=client["address"])).items():
            lineage = set(parents(state["class"],state["item"][key]["category"]))
            if key not in own and not retired(state,key) and lineage & ON_A_PORT and not lineage & NOT_A_DEVICE:
                found[key] = why
        # A MAC or IP address says more than a name.
        strong = {k:w for k,w in found.items() if {"MAC","IP address"} & set(w)}
        return strong or found, bool(strong)

    matched, others, waiting = {}, [], set()
    for client in wired:
        found, strong = fits(client)
        if len(found) == 1:
            key, why = next(iter(found.items()))
            matched.setdefault(key,[]).append((client,strong,why))
        else:
            others.append(dict(id=cable(client["mac"]),label=plain_name(client),virtual=re.sub("[^0-9a-f]","",client["mac"].casefold())[:6] in VIRTUAL,
                               name=client["name"],switch=by_ref[client["uplink"]]["name"] if client["uplink"] in by_ref else "",
                               port=client["port"],network=by_ref[client["network"]]["name"] if client["network"] in by_ref else "",
                               unclear=len(found)))
    through, below, runs_on = 0, {}, {}
    for edge in state["relation"].values():
        if edge["active"] and edge["name"] == "runs-on":
            runs_on.setdefault(edge["subject"],set()).add(edge["target"])
    for key,rows in sorted(matched.items()):
        machine = key in hosted or BEHIND_A_HOST & set(parents(state["class"],state["item"][key]["category"]))
        through += bool(machine)
        reported = {}
        if machine and len(runs_on.get(key,())) == 1 and all(s for _,s,_ in rows):
            below.setdefault(next(iter(runs_on[key])),{})[key] = {(c["uplink"],c["port"]) for c,_,_ in rows if c["uplink"] in by_ref and c["port"]}
        for client,_,_ in rows:
            # A virtual machine shows up on the port of its host. The host is what is plugged in there.
            if client["uplink"] in by_ref and not machine:
                reported.setdefault(client["uplink"],set()).update([client["port"]] if client["port"] else [])
            if client["network"] in by_ref:
                reported.setdefault(client["network"],set())
        waiting |= {by_ref[ref]["name"] for ref in reported if ref not in ready}
        compare(key,reported,", ".join(sorted({w for _,_,why in rows for w in why})),all(s for _,s,_ in rows))
    # A host often reports nothing itself. If all of its machines are seen on one port, that is the port of the host.
    for host,seen in sorted(below.items()):
        places = set().union(*seen.values())
        if host not in matched and host not in own and len(seen) >= 2 and len(places) == 1 and all(seen.values()) and not retired(state,host):
            (uplink,port), = places
            compare(host,{uplink:{port}},f"the port of its {len(seen)} machines")
    return placements, dict(total=len(wired),matched=len(matched),through=through,waiting=sorted(waiting),
                            ports=not wired or any(c["port"] for c in wired),
                            others=sorted(others,key=lambda o:(o["switch"],o["port"] or 0,o["name"].casefold())))


def place(p):
    return digest(["connection",p["guest"],p["host"],p["name"]])


def moved(state, feed, placements):
    """Cables that were moved since a person confirmed them. Worth a decision even when nobody was looking."""
    rows, plan = [], {}
    for p in placements:
        # Another network is seen by the address, for every tool, and asked with the suggested connections.
        if not p["previous"] and not p["was"] or state["item"][p["host"]]["category"] in NOT_A_DEVICE:
            continue
        name = state["item"][p["guest"]]["name"]+" → "+state["item"][p["host"]]["name"]+(", port "+", ".join(map(str,p["ports"])) if p["ports"] else "")
        ref = place(p)
        rows.append(dict(ref=ref,name=name,external=p["id"],source="connection",feed=feed+" / Connections",raw={}))
        plan[ref] = ("review","Reported on another port or device than you confirmed")
    return rows, plan


class Chosen(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    chosen: list[str] = Field(min_length=1, max_length=MOST)
    reason: str = Field(max_length=1000)
    # Not right, or suggest them again after all.
    action: Literal["accept","refuse","ask again"] = "accept"


class Device(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ids: list[str] = Field(min_length=1, max_length=16)
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(max_length=128)
    kind: str = Field(default="", max_length=64, pattern=r"^[^\x00-\x1f]*$")


class Devices(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    reason: str = Field(max_length=1000)
    devices: list[Device] = Field(min_length=1, max_length=100)


def register_wiring(app, identity, connect):
    from core.inventory import Change, change, chosen as named, preview, require, snapshot

    @app.post("/inventory/apply-connections")
    def apply(c:Chosen,user=Depends(identity)):
        """The source is read again. Only what a person saw and chose is written."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        require(c.provider in APPS and c.reason.strip(),"Say how you know this.")
        with connect() as db:
            state, config = snapshot(db,user.tenant), appstate.current(db,user.tenant,c.provider)
        result = preview(state,config,c.provider,named(c.provider,c.connection))
        found = {p["id"]:p for p in result["refused" if c.action == "ask again" else "placements"]}
        if not set(c.chosen) <= set(found):
            raise HTTPException(409,"The source reports something else now. Preview again.")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,c.provider))
            if snapshot(db,user.tenant)["revision"] != state["revision"] or appstate.current(db,user.tenant,c.provider)["revision"] != config["revision"]:
                raise HTTPException(409,"Inventory or connection changed. Preview again.")

            def save(p, target, **more):
                change(db,user,state,Change(revision=state["revision"],kind="relation",subject=p["guest"],target=target,name=p["name"],
                                            reason=c.reason.strip(),**more),None,p["ports"])
            if c.action != "accept":
                for key in dict.fromkeys(c.chosen):
                    save(found[key],found[key]["host"],action="refuse" if c.action == "refuse" else "undo")
                findings.settle(db,user.tenant,c.provider,named(c.provider,c.connection),{place(found[key]) for key in c.chosen})
                return {"applied":0,"replaced":0,"refused":len(set(c.chosen))}
            ended = set()
            for key in dict.fromkeys(c.chosen):
                p = found[key]
                for old in p["previous"]:
                    if (p["guest"],old) not in ended:
                        ended.add((p["guest"],old))
                        save(p,old,action="undo")
                save(p,p["host"])
            findings.settle(db,user.tenant,c.provider,named(c.provider,c.connection),{place(found[key]) for key in c.chosen})
        return {"applied":len(set(c.chosen)),"replaced":len(ended)}

    @app.post("/inventory/add-devices")
    def add(c:Devices,user=Depends(identity)):
        """Items for devices that a person picked from the list of what is on a cable, with their record and their connection."""
        from core.inventory import parents
        from core.reconcile import index_inventory
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        require(c.provider in APPS and APPS[c.provider].manifest.get("wired") and c.reason.strip(),"Say how you know this.")
        with connect() as db:
            state, config = snapshot(db,user.tenant), appstate.current(db,user.tenant,c.provider)
        got, connection = [], named(c.provider,c.connection)
        free = {o["id"] for o in preview(state,config,c.provider,connection,got).get("wired",{}).get("others",[]) if not o["unclear"]}
        asked, index, seen = [i for d in c.devices for i in d.ids], index_inventory(state), set()
        if len(set(asked)) != len(asked) or not set(asked) <= free:
            raise HTTPException(409,"The source reports something else now. Preview again.")
        for d in c.devices:
            name = " ".join(d.name.split())
            lineage = set(parents(state["class"],d.category)) if d.category in state["class"] else set()
            require(name and lineage & ON_A_PORT and not lineage & NOT_A_DEVICE,"Give it a name and choose what it is.")
            if name.casefold() in seen or any(k for k in candidates(index,name,{})):
                raise HTTPException(409,f"“{name}” is in the inventory already. Choose another name, or add the network address there.")
            seen.add(name.casefold())
        macs = {cable(w["mac"]):w["mac"] for w in got[0][2]}
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,c.provider))
            if snapshot(db,user.tenant)["revision"] != state["revision"] or appstate.current(db,user.tenant,c.provider)["revision"] != config["revision"]:
                raise HTTPException(409,"Inventory or connection changed. Preview again.")
            reason, made = c.reason.strip(), []
            for d in c.devices:
                fields = dict(mac=", ".join(macs[i] for i in d.ids),**({"device_kind":d.kind.strip()} if d.kind.strip() else {}))
                made.append(change(db,user,state,Change(revision=state["revision"],kind="item",name=" ".join(d.name.split()),category=d.category,fields=fields,reason=reason),None)["ref"])
            # The same reading again, now that the items are there: which record belongs to them, and where they are plugged in.
            now = snapshot(db,user.tenant)
            result, known = preview(now,config,c.provider,connection,got), set()
            for row in result["rows"]:
                if row["source"] in LINK_ONLY and not row["linked"] and len(row["matches"]) == 1 and row["matches"][0] in set(made)-known:
                    known.add(row["matches"][0])
                    change(db,user,now,Change(revision=now["revision"],kind="link",provider=c.provider,ref=row["ref"],action="link",target=row["matches"][0],reason=reason),row)
            joined = [p for p in result["placements"] if p["guest"] in made and p["sure"]]
            for p in joined:
                change(db,user,now,Change(revision=now["revision"],kind="relation",subject=p["guest"],target=p["host"],name=p["name"],reason=reason),None,p["ports"])
            findings.settle(db,user.tenant,c.provider,connection,{place(p) for p in joined})
        return dict(added=len(made),connected=len(joined),items=made)
