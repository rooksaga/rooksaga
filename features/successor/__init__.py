"""An old machine and the one that took its place: almost the same name, one switched off and the other one running.

They are two machines and stay two records. This only asks whether the old one is still needed. Nothing changes by itself."""
import re

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core.rights import manager
from core.inventory import lifecycle, parents, snapshot

OFF, ON = {"stopped","offline","off","shutdown"}, {"running","online","on"}
# What people add to a name when they build something again.
AGAIN = re.compile(r"[-_. ]*(?:v?\d{1,3}|new|old|neu|alt|ny|gammel|next|backup|bak|copy|legacy|temp|tmp)$")
MOST = 50


def stem(name):
    """The name without a domain and without what counts or renews. Empty if too little is left to compare."""
    short = " ".join(name.casefold().split())
    short = short.split(".")[0] if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+",short) else short
    while (cut := AGAIN.sub("",short)) != short and len(cut) >= 3:
        short = cut
    return short if len(short) >= 3 and re.search(r"[^\W\d_]{3}",short) else ""


def numbered(name):
    return bool(re.search(r"\d$",name.casefold().split(".")[0].strip()))


def power(state):
    """What the sources last said about each item. Only a clear answer counts."""
    said = {}
    for ref,link in state["link"].items():
        if link.get("target") and ref in state["source"]:
            value = str((state["source"][ref].get("raw") or state["source"][ref]["fields"]).get("power_state","")).casefold()
            if value in OFF | ON:
                said.setdefault(link["target"],set()).add(value in ON)
    return {k:v == {True} for k,v in said.items() if len(v) == 1}


def pairs(state, apart=()):
    on, near = power(state), {}
    for key,item in state["item"].items():
        if key in on and lifecycle(item) == "active" and "Compute" in parents(state["class"],item["category"]) and (word := stem(item["name"])):
            near.setdefault(word,[]).append(key)
    needs, found = {}, []
    for e in state["relation"].values():
        if e["active"] and e["target"] in state["item"]:
            needs.setdefault(e["target"],[]).append(state["item"][e["subject"]]["name"])
    for keys in near.values():
        running = [k for k in keys if on[k]]
        # Several running ones are a group of the same kind, and one that is off is just resting.
        if len(running) != 1:
            continue
        found += [dict(old=k,new=running[0],old_name=state["item"][k]["name"],new_name=state["item"][running[0]]["name"],needed_by=sorted(needs.get(k,[]))[:5])
                  for k in keys if not on[k] and (k,running[0]) not in apart
                  # box-1 and box-2 are two of a kind. Asking about them would be a question too many.
                  and not (numbered(state["item"][k]["name"]) and numbered(state["item"][running[0]]["name"]))]
    return sorted(found,key=lambda p:p["old_name"].casefold())[:MOST]


def open_pairs(db, tenant, state):
    return pairs(state,{(r["old"],r["new"]) for r in db.execute("SELECT DISTINCT old,new FROM kept_apart WHERE tenant=%s",(tenant,))})


class Both(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    old: str = Field(max_length=128)
    new: str = Field(max_length=128)


def waiting(db, tenant, state):
    """One task for all pairs. It is about no CI, so the administrators get it."""
    if not (old := len(open_pairs(db,tenant,state))):
        return []
    return [dict(key="same:old",version=old,kind="identity",title="Replaced machines?",
                 ask=f"{old} {'machine is' if old == 1 else 'machines are'} switched off, and one with almost the same name runs. {'Is it' if old == 1 else 'Are they'} still needed?",
                 why="Machines without a responsible person",count=old,page="Identity review",administrators=True,stays=True)]


def register(app, identity, connect):
    @app.get("/inventory/successors")
    def show(user=Depends(identity)):
        with connect() as db:
            return dict(pairs=open_pairs(db,user.tenant,snapshot(db,user.tenant)),manager=manager(user))

    @app.post("/inventory/successors")
    def keep(b:Both,user=Depends(identity)):
        """Both are needed. The question does not come back for these two."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('successor'))",(user.tenant,))
            if not any((p["old"],p["new"]) == (b.old,b.new) for p in open_pairs(db,user.tenant,snapshot(db,user.tenant))):
                raise HTTPException(409,"This changed meanwhile. The page shows the current state.")
            db.execute("INSERT INTO kept_apart(tenant,old,new,actor) VALUES (%s,%s,%s,%s)",(user.tenant,b.old,b.new,user.subject))
        return dict(kept=True)
