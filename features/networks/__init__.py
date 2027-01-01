"""Where a device stands, told by its address. A network with one location knows it for everything in it.
Only recorded facts are compared, and a person decides."""
import ipaddress

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import dots
from apps.kit import digest
from core.rights import manager
from core.inventory import Change, change, parents, resolve, retired, snapshot
from core.locations import MOST, homeless

NETWORK = "Network segment"


def values(state, facts, key, attribute):
    """What anybody says about it: a person, a source, or a tool that was asked."""
    said = {str(f["value"]) for f in state["item"][key].get("resolved",{}).get(attribute,{}).get("facts",[])}
    return said | {str(f["value"]) for f in facts.get(key,[]) if f["attribute"] == attribute}


def ranges(state, facts):
    """Every network to its addresses. One without a location counts too: an address that fits two of them says nothing."""
    found = []
    for key,i in state["item"].items():
        if NETWORK in parents(state["class"],i["category"]) and not retired(state,key):
            for text in values(state,facts,key,"address_range"):
                try:
                    found.append((ipaddress.ip_network(text.strip(),strict=False),key))
                except ValueError:
                    pass
    return found


def told(state, facts, nets, key):
    """The one network that all addresses of a CI belong to, if it has a location. Otherwise None."""
    fits = set()
    for text in values(state,facts,key,"address"):
        try:
            address = ipaddress.ip_address(text.strip())
        except ValueError:
            continue
        fits |= {n for net,n in nets if address.version == net.version and address in net}
    network = next(iter(fits)) if len(fits) == 1 else None
    return network if network and state["item"][network]["place"] in state["place"] else None


def apart(state, one, other):
    """Neither place is inside the other one."""
    return one not in parents(state["place"],other) and other not in parents(state["place"],one)


def about(state, facts, nets, key, right=()):
    """What the network of a CI says about its location: "new" where none is recorded, "other" where another one is."""
    if NETWORK in parents(state["class"],state["item"][key]["category"]) or not (network := told(state,facts,nets,key)):
        return None
    row, place = state["item"][key], state["item"][network]["place"]
    names = dict(item=key,name=row["name"],network=network,network_name=state["item"][network]["name"],place=place,place_name=state["place"][place]["name"],mark=digest(["where",key,row["place"],place]))
    if key in homeless(state):
        return dict(names,kind="new")
    # What runs on something stands where that stands. The question belongs to the page of what carries it.
    if row["place"] and not row["through"] and apart(state,row["place"],place) and names["mark"] not in right:
        return dict(names,kind="other",here=state["place"][row["place"]]["name"])
    return None


def right(db, tenant):
    """What a person called right although the network says something else."""
    return {r["mark"] for r in db.execute("SELECT DISTINCT ON (mark) mark,fine FROM advice_answer WHERE tenant=%s ORDER BY mark,id DESC",(tenant,)).fetchall() if r["fine"]}


def suggested(db, tenant, state, only=None):
    """For one CI or for all of them. The facts of the inventory have to be resolved before."""
    facts = dots.stored(db,tenant)
    if not (nets := ranges(state,facts)):
        return []
    fine = right(db,tenant)
    return [r for k in ([only] if only else state["item"]) if not retired(state,k) and (r := about(state,facts,nets,k,fine))]


class Where(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # CI to the mark of exactly what was shown.
    items: dict[str,str] = Field(min_length=1,max_length=MOST)
    answer: str = Field(default="there",pattern="^(there|right)$")


def still_missing(db, tenant, state, ref):
    """The address says where it stands. This line takes the place of the one of the core."""
    if not (said := next(iter(suggested(db,tenant,state,ref)),None)):
        return []
    says = f"Its address belongs to the network {said['network_name']}, and that is in {said['place_name']}" if said["kind"] == "new" else \
        f"Recorded in {said['here']}, but its address belongs to the network {said['network_name']} in {said['place_name']}"
    return [dict(what="place",title="Where it stands",says=says,where=said)]


def register(app, identity, connect):
    @app.get("/inventory/where")
    def show(user=Depends(identity)):
        if not manager(user):
            return dict(places=[])
        with connect() as db:
            state = snapshot(db,user.tenant)
            resolve(state)
            return dict(places=sorted(suggested(db,user.tenant,state),key=lambda r:(r["place_name"].casefold(),r["name"].casefold())))

    @app.post("/inventory/where")
    def save(w:Where, user=Depends(identity)):
        """Saves the locations that a person accepted, all or none, or remembers that the recorded one is right."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            resolve(state)
            rows = {r["item"]:r for r in suggested(db,user.tenant,state)}
            if any(k not in rows or rows[k]["mark"] != m or w.answer == "right" and rows[k]["kind"] != "other" for k,m in w.items.items()):
                raise HTTPException(409,"This changed meanwhile. Look at it again.")
            for key in w.items:
                if w.answer == "right":
                    db.execute("INSERT INTO advice_answer(tenant,mark,fine,actor) VALUES (%s,%s,true,%s)",(user.tenant,rows[key]["mark"],user.subject))
                    continue
                now = snapshot(db,user.tenant)
                old = now["item"][key]
                change(db,user,now,Change(revision=now["revision"],kind="item",ref=key,name=old["name"],category=old["category"],place=rows[key]["place"],fields=old["fields"],reason=old["reason"]),None)
        return dict(saved=len(w.items))
