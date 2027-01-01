"""Where things are, suggested in a talk and decided once: new locations, changed ones, and the CIs that are there.
Each is saved by the function that its page uses, all in one step."""
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import proposals
from core.inventory import Change, carriers, change, parents, retired, snapshot

KIND = "locations"
MOST, FITS_ON_CARD = 300, 8


def refuse(status, text):
    raise HTTPException(status,text)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Location(Strict):
    id: str = Field(default="",max_length=128,description="Only to rename or move one that exists. From list_choices")
    name: str = Field(default="",max_length=255,description="Needed for a new one")
    type: str = Field(default="",max_length=80,description="In your person's words, such as site, building, room or rack")
    inside: str | None = Field(default=None,max_length=255,description="ID of the location around it, or the name of a new one that stands earlier in this list. Empty: it is not inside another one")


class There(Strict):
    # An assistant that connected earlier may still send a field from before.
    model_config = ConfigDict(extra="ignore",str_strip_whitespace=True)
    ci: str = Field(max_length=128,description="ID of the CI, from search")
    location: str = Field(max_length=255,description="ID of a location, or the name of a new one in this suggestion")


def on_top(state, ci):
    """What runs on it or is a part of it, also through others."""
    found, queue = [], [ci]
    while queue:
        key = queue.pop(0)
        for e in state["relation"].values():
            if e["active"] and e["target"] == key and e["name"] in ("runs-on","stored-on","part-of") and e["subject"] not in (ci,*found):
                found.append(e["subject"]); queue.append(e["subject"])
    return found


def homeless(state):
    """What stands somewhere by itself and has no location. Not a service, and not what runs on something else. The page counts the same way."""
    carried = {e["subject"] for e in state["relation"].values() if e["active"] and e["name"] in ("runs-on","stored-on","part-of")}
    return [k for k,i in state["item"].items() if not i["place"] and k not in carried and not retired(state,k)
            and {"Compute","Network device","Hardware component"} & set(parents(state["class"],i["category"]))]


def package(state, places, there, reason):
    """The suggestion as it is kept. Every CI is named in it, so a person decides about exactly these."""
    if not places and not there:
        refuse(422,"Nothing to suggest.")
    kept, new = [], {}
    def find(said):
        if said in state["place"]:
            return said
        if said.casefold() in new:
            return new[said.casefold()]
        refuse(422,f"“{said}” is no location. Use an ID from list_choices, or the name of a new one that stands earlier in this suggestion.")
    for i,p in enumerate(places):
        old = state["place"].get(p.id)
        if p.id and not old:
            refuse(422,"Use the IDs from list_choices.")
        if not old and (not p.name or p.name.casefold() in new):
            refuse(422,"Every new location needs a name, and each name only once.")
        row = dict(ref=p.id,name=p.name or old["name"],type=p.type or (old["category"] if old else ""),
                   parent=(old["parent"] if old else "") if p.inside is None else find(p.inside) if p.inside else "")
        if old and (row["name"],row["type"],row["parent"]) == (old["name"],old["category"],old["parent"]):
            refuse(422,f"Nothing would change for “{old['name']}”.")
        if not old:
            new[p.name.casefold()] = f"new:{i}"
        kept.append(row)
    where = {}
    for t in there:
        if t.ci not in state["item"] or retired(state,t.ci):
            refuse(422,"Name CIs by their ID from search, and none that is retired.")
        on, name = carriers(state,t.ci,("runs-on",)), lambda k:state["item"][k]["name"]
        if len(on) == 1:
            refuse(422,f"{name(t.ci)} runs on {name(on[0])}, so it stands where that stands. Leave it out, and say where {name(on[0])} is.")
        where[t.ci] = find(t.location)
    where = {k:p for k,p in where.items() if state["item"][k]["place"] != p}
    if not kept and not where:
        refuse(422,"These CIs are recorded there already.")
    if len(where) > MOST:
        refuse(422,f"At most {MOST} CIs at once.")
    return dict(kind=KIND,ref="",action="",reason=reason,places=kept,items=where)


def involved(c):
    return list(c["items"])


def base(state, c):
    """The locations it was made for, next to its CIs."""
    used = {p["ref"] for p in c["places"]}|{p["parent"] for p in c["places"]}|set(c["items"].values())
    return {"place:"+k:state["place"][k]["revision"] for k in used if k in state["place"]}


def title(state, c):
    new, old, n = [p for p in c["places"] if not p["ref"]], [p for p in c["places"] if p["ref"]], len(c["items"])
    parts = ([f"New location: {new[0]['name']}" if len(new) == 1 else f"{len(new)} new locations"] if new else [])
    parts += [f"Change {old[0]['name']}" if len(old) == 1 else f"Change {len(old)} locations"] if old else []
    parts += [f"Say where {state['item'][next(iter(c['items']))]['name'] if n == 1 else f'{n} CIs'} {'is' if n == 1 else 'are'}"] if n else []
    return " · ".join(parts)


def rows(state, c, responsible=True):
    called = lambda p:c["places"][int(p[4:])]["name"] if p.startswith("new:") else state["place"].get(p,{}).get("name","is gone")
    def path(p):
        if p.startswith("new:"):
            above = c["places"][int(p[4:])]["parent"]
            return (path(above)+" / " if above else "")+called(p)
        return " / ".join(state["place"][k]["name"] for k in reversed(list(parents(state["place"],p)))) if p in state["place"] else "is gone"
    result = []
    for i,p in enumerate(c["places"]):
        old = state["place"].get(p["ref"])
        if not old:
            result.append(["New location",path(f"new:{i}")+(" · "+p["type"] if p["type"] else "")])
        else:
            result += [["Rename",f"{old['name']} to {p['name']}"]] if p["name"] != old["name"] else []
            result += [["Type",f"{p['name']} · {p['type']}"]] if p["type"] != old["category"] else []
            result += [["Move",f"{p['name']} to {path(p['parent']) if p['parent'] else 'the top level'}"]] if p["parent"] != old["parent"] else []
    for place in sorted(set(c["items"].values()),key=lambda p:(called(p).casefold(),p)):
        names = sorted((state["item"][k]["name"]+(f" (until now {called(state['item'][k]['place'])})" if state["item"][k]["place"] else "") for k,p in c["items"].items() if p == place),key=str.casefold)
        result.append([f"In {called(place)}"+(f" · {len(names)}" if len(names) > 1 else ""),", ".join(names)])
    return result


def warnings(db, tenant, state, c):
    have = {p["name"].casefold() for p in state["place"].values()}
    return [f"A location “{p['name']}” exists already. Is it the same?" for p in c["places"] if not p["ref"] and p["name"].casefold() in have]


def long(c):
    return len(c["items"]) > FITS_ON_CARD


def leads(db, tenant, c):
    """The list of locations, before the CIs that are there."""
    return [dict(page="Locations",id=None,name="Locations",at=0)]


def apply(db, user, c, author, account, note):
    """Saves every part, or raises and nothing is saved."""
    made, first = [], None
    real = lambda p:made[int(p[4:])] if p.startswith("new:") else p
    for p in c["places"]:
        state = snapshot(db,user.tenant)
        made.append(change(db,user,state,Change(revision=state["revision"],kind="place",ref=p["ref"],name=p["name"],parent=real(p["parent"]),category=p["type"],reason=c["reason"]),None)["ref"])
    state = snapshot(db,user.tenant)
    for key,p in c["items"].items():
        if retired(state,key):
            refuse(422,f"“{state['item'][key]['name']}” is retired.")
        # Only the location is new. Its purpose is the reason of a CI, so it stays.
        old = state["item"][key]
        change(db,user,state,Change(revision=state["revision"],kind="item",ref=key,name=old["name"],category=old["category"],place=real(p),fields=old["fields"],reason=old["reason"]),None)
        first = first or key
    return first or made[0], made[0] if made else first


def propose(connect, tenant, person, caller, places, there, reason, evidence, rule=""):
    """Where things are, as one suggestion. Tried out now under all rules, and nothing of that stays."""
    return proposals.propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:package(state,places,there,why),rule)
