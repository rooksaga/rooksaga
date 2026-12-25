"""Who answers for something, who helps when it fails, and who keeps its articles correct.

One answer per service is enough: a CI takes it from its service, and what nobody said is answered by the next duty. What is recorded closer counts more.
Nothing is stored here. The owner and the support team are links in the graph, the steward of a service is its knowledge
assignment, and the one of a library stands in the library."""
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

import people
from integrations import full
from inventory import parents, resolve, retired, snapshot

# In the order of a question: what it is called, and what the person does.
DUTIES = {"owner":("Service owner","looks after"),"support":("Support team","helps with"),"steward":("Knowledge steward","keeps the articles about")}
LINKS = {"owner":"accountable for","support":"supports"}
# Who is asked when nobody has the duty itself.
NEXT = {"owner":("owner",),"support":("support","owner"),"steward":("steward","support","owner")}
FITS = {"owner":"ownership","support":"support","steward":"knowledge","library":"knowledge"}


def recorded(db, tenant, duty):
    """Confirmed links only: item to parties. A suggestion from a source or an agent counts for nothing."""
    from shared_graph import latest, live, today
    records, day = latest(db,tenant), today(db)
    links = [r for r in records.values() if r["type"] == "relationship" and live(r,day)]
    users = {r["target"]:r["source"] for r in links if r["name"] == "represents"}
    result = {}
    for r in links:
        if r["name"] == LINKS[duty] and r["origin"] in ("declared","confirmed"):
            source = users.get(r["source"],r["source"])
            if source.startswith("directory:") and r["target"].startswith("item:"):
                result.setdefault(r["target"][5:],set()).add(source[10:])
    return result


def fits(entry, duty):
    """People, and groups for this purpose. A group without a purpose is older than purposes."""
    return entry["active"] and (entry["kind"] == "user" or not entry.get("purposes") or FITS[duty] in entry["purposes"])


def first_level(entries):
    """The groups that take every report first, if somebody is in them."""
    from tasks import members
    return sorted((k for k,e in entries.items() if e["kind"] == "group" and e["active"] and "support" in e["purposes"] and e["level"] == 1 and members(entries,k)),
                  key=lambda k:entries[k]["name"].casefold())


def finder_of(db, tenant, state=None):
    from articles import directory, scopes
    from tasks import Finder, recorded_owners
    if not state:
        state = snapshot(db,tenant)
        resolve(state)
    return Finder(state,directory(db,tenant),scopes(db,tenant),recorded_owners(db,tenant),recorded(db,tenant,"support"))


def owners_to_tell(finder, key):
    """The owners of the services that need it, each with the services by name. They are informed, they do not repair it."""
    from tasks import members
    told = {}
    for a in finder.affected(key):
        for p in finder.at("owner",a["item"]):
            told.setdefault(p,set()).add(a["name"])
    return [dict(name=finder.name(p),services=sorted(s)) for p,s in sorted(told.items(),key=lambda x:finder.name(x[0]).casefold())]


def on_failure(db, tenant, finder, key):
    """Who gets it when it fails, step by step. An empty step is left out, and a guess is never made."""
    from owned import for_item
    from tasks import fallback
    entries, steps = finder.entries, []
    for g in first_level(entries):
        steps.append(dict(level=1,name=entries[g]["name"],why="takes every report first"))
    party, why = finder.duty("support",key)
    if party:
        steps.append(dict(level=2,name=entries[party]["name"],why=why.removeprefix(entries[party]["name"]+" ")))
    for c in for_item(db,tenant,finder.state,key,False)["contracts"]:
        if c["helps"] and not c["over"]:
            steps.append(dict(level=3,name=c["provider"] or c["name"],why="helps through the contract "+c["name"]))
    back = fallback(db,tenant)
    return dict(steps=steps,unclear=None if party else why,fallback=entries[back]["name"] if back else "the administrators",inform=owners_to_tell(finder,key))


def register_duties(app, identity, connect):
    import handover
    import libraries
    import tasks

    @app.get("/duties.js")
    def script(user=Depends(identity)):
        return FileResponse("duties.js",media_type="text/javascript")

    @app.get("/duties")
    def show(user=Depends(identity)):
        """Every service with its three answers, and every library with its steward."""
        with connect() as db:
            finder = finder_of(db,user.tenant)
            state, entries, asked = finder.state, finder.entries, handover.read(db,user.tenant)
            me = people.person_of(db,user)
            me, linked = me and str(me["id"]), handover.able(db,user.tenant)
            waits = {}
            for r,items in handover.asks(asked,state,entries,shelves := libraries.libraries(db,user.tenant)):
                for i in items:
                    waits[r["duty"],i] = dict(id=str(r["id"]),to=handover.name(entries,r["party"]),since=r["recorded_at"],mine=bool(me) and me in tasks.members(entries,r["party"]))
            back = tasks.fallback(db,user.tenant)

        def row(key):
            answers = {}
            for d in DUTIES:
                party, why = finder.duty(d,key)
                answers[d] = dict(name=party and entries[party]["name"],here=bool(finder.at(d,key)),why=why,waiting=waits.get((d,key)))
            return dict(id=key,name=state["item"][key]["name"],answers=answers)
        services = [k for k,i in state["item"].items() if not retired(state,k) and not i.get("service") and "Service" in parents(state["class"],i["category"])]
        return dict(duties=[dict(id=k,name=n) for k,(n,_) in DUTIES.items()],may=full(user),
                    services=sorted(map(row,services),key=lambda r:r["name"].casefold()),
                    libraries=[dict(id=k,name=l["name"],steward=entries[l["steward"]]["name"] if l["steward"] in entries else None,waiting=waits.get(("library",k)))
                               for k,l in sorted(shelves.items(),key=lambda x:x[1]["name"].casefold()) if l["active"]],
                    first=[entries[g]["name"] for g in first_level(entries)],fallback=entries[back]["name"] if back else None,
                    choices={d:sorted((dict(id=k,name=e["name"],kind=e["kind"],me=k == me) for k,e in entries.items() if fits(e,d) and tasks.members(entries,k) & linked),
                                      key=lambda r:(not r["me"],r["kind"],r["name"].casefold())) for d in FITS} if full(user) else {})

    @app.get("/duties/item/{ref}")
    def about(ref:str,user=Depends(identity)):
        with connect() as db:
            finder = finder_of(db,user.tenant)
            if ref not in finder.state["item"]:
                raise HTTPException(404,"Unknown CI")
            if retired(finder.state,ref):
                return dict(steps=[],unclear=None,fallback=None,inform=[])
            return on_failure(db,user.tenant,finder,ref)
