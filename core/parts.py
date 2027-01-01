"""Parts of a host that machines take for themselves, such as a graphics card or a stick in a port.

A tool knows the place, never what is plugged in. So a person gives the name once, and the component keeps where it sits.
Which attribute names the place, and which one leads to it, is written in the model."""
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core import dots
from core.attributes import LIST
from core.rights import manager
from core.inventory import Change, change, parents, resolve, retired, snapshot

COMPONENT = "Hardware component"
USES, SITS = "uses_device", "device_at"


def split(place):
    """home/rack1 · PCI 03:00 is the slot "PCI 03:00" of the host "home/rack1"."""
    host, _, spot = place.partition(" · ")
    return host, spot or place


def components(state):
    return [k for k,i in state["item"].items() if i["category"] in state["class"] and COMPONENT in parents(state["class"],i["category"]) and not retired(state,k)]


def waiting(state, facts, left_out=()):
    """Places that machines take and no component names yet. state is resolved.

    PCI slots with exactly the same machines stand together, because a card often has several. A port is always asked about alone."""
    has = dots.held(state,facts)
    named = {v for own in has.values() for v in own.get(SITS,{})}
    taken, source = {}, {}
    for key,own in has.items():
        for place,feed in own.get(USES,{}).items():
            if place not in named and place not in left_out:
                taken.setdefault(place,set()).add(key)
                source.setdefault(place,feed)
    groups = {}
    for place,users in taken.items():
        host, spot = split(place)
        groups.setdefault((host,frozenset(users),"" if spot.startswith("PCI ") else spot),[]).append(place)
    needs = {(e["subject"],e["target"]) for e in state["relation"].values() if e["active"] and e["name"] == "depends-on"}
    name = lambda k:state["item"][k]["name"]
    result = []
    for (host,users,_),places in groups.items():
        known = [dict(item=c,name=name(c),needed=any((u,c) in needs for u in users)) for c in components(state)]
        result.append(dict(places=sorted(places),spots=[split(p)[1] for p in sorted(places)],host=host,source=source[places[0]],
                           users=[dict(item=u,name=name(u)) for u in sorted(users,key=lambda u:(name(u).casefold(),u))],
                           known=sorted(known,key=lambda c:(not c["needed"],c["name"].casefold()))))
    return sorted(result,key=lambda p:(-len(p["users"]),p["host"],p["places"]))


def choices(db, tenant):
    rows = db.execute("SELECT DISTINCT ON (place) place,left_out FROM part_choice WHERE tenant=%s ORDER BY place,id DESC",(tenant,)).fetchall()
    return sorted(r["place"] for r in rows if r["left_out"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Named(Strict):
    places: list[str] = Field(min_length=1,max_length=64)
    # The machines that were shown. If there are others by now, the person has to look again.
    users: list[str] = Field(min_length=1,max_length=500)
    item: str = Field(default="",max_length=128)
    name: str = Field(default="",max_length=255)
    purpose: str = Field(default="",max_length=1000)


class Left(Strict):
    places: list[str] = Field(min_length=1,max_length=64)
    left_out: bool


def register_parts(app, identity, connect):
    @app.get("/parts.js")
    def script(user=Depends(identity)):
        return FileResponse("parts.js",media_type="text/javascript")

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    def look(db, user):
        state, facts = snapshot(db,user.tenant), dots.stored(db,user.tenant)
        resolve(state)
        return state, facts

    @app.get("/inventory/parts")
    def show(user=Depends(identity)):
        """What waits for a name, from the database. No tool is asked."""
        with connect() as db:
            state, facts = look(db,user)
            out = choices(db,user.tenant)
            return dict(parts=waiting(state,facts,out),left_out=out,manager=manager(user))

    @app.post("/inventory/parts")
    def name_it(n: Named, user=Depends(administrator)):
        """Creates the component, or says where a known one sits now, and connects the machines that take it. All of it or nothing."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state, facts = look(db,user)
            part = next((p for p in waiting(state,facts,choices(db,user.tenant)) if set(n.places) <= set(p["places"])),None)
            if not part or {u["item"] for u in part["users"]} != set(n.users):
                raise HTTPException(409,"This was decided meanwhile, or the tool reports something else now. Look at it again.")
            places = sorted(set(n.places))
            if n.item:
                if n.item not in components(state):
                    raise HTTPException(422,"Choose a component that is not retired.")
                old = state["item"][n.item]
                # It moved: a place that no machine takes any more is not where it sits.
                used = {v for own in dots.held(state,facts).values() for v in own.get(USES,{})}
                places = sorted({p for p in str(old["fields"].get(SITS,"")).split(", ") if p in used} | set(places))
                body = dict(ref=n.item,name=old["name"],category=old["category"],place=old["place"],reason=old["reason"],fields=old["fields"]|{SITS:", ".join(places)})
            else:
                name = " ".join(n.name.split())
                if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
                    raise HTTPException(409,f"There is a CI “{name}” already. Choose it from the list, or take another name.")
                body = dict(name=name,category=COMPONENT,reason=n.purpose.strip(),fields={SITS:", ".join(places)})
            item = change(db,user,state,Change(revision=state["revision"],kind="item",**body),None)["ref"]
            state = snapshot(db,user.tenant)
            there = {e["subject"] for e in state["relation"].values() if e["active"] and e["name"] == "depends-on" and e["target"] == item}
            for u in part["users"]:
                if u["item"] not in there:
                    change(db,user,state,Change(revision=state["revision"],kind="relation",subject=u["item"],target=item,name="depends-on",
                                                reason=f"Reported by {part['source']}: {LIST[USES]['label']} · {', '.join(sorted(set(n.places)))}"),None)
            # Whoever says where a part sits has also said which host it is a part of.
            state = snapshot(db,user.tenant)
            resolve(state)
            for c in dots.connections(state,facts):
                if c["subject"] == item and c["name"] == "part-of":
                    dots.settle(db,user,state,c,True)
            return dict(item=item,connected=len(part["users"]))

    @app.post("/inventory/parts/leave")
    def leave(l: Left, user=Depends(administrator)):
        """Not asked again, or asked again after all. The inventory does not change."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            out = set(choices(db,user.tenant))
            state, facts = look(db,user)
            open_ = {p for w in waiting(state,facts,out) for p in w["places"]}
            if not set(l.places) <= (open_ if l.left_out else out):
                raise HTTPException(409,"This was decided meanwhile. Look at it again.")
            for place in sorted(set(l.places)):
                db.execute("INSERT INTO part_choice(tenant,place,left_out,actor) VALUES (%s,%s,%s,%s)",(user.tenant,place,l.left_out,user.subject))
            return dict(done=len(l.places))
