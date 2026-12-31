"""What stands first on the page of a CI: the facts that its class leads with, and what a person still has to say.
The model names the facts for each class. No class, no fact and no tool is named here."""
from fastapi import Depends, HTTPException

import extensions
from inventory import CATALOG, carriers, parents, resolve, retired, snapshot
from rights import full, manager

MOST, LISTED = 6, CATALOG["attributes"]
# How a CI is described that nobody has described yet.
REPORTED, SHORT = "As reported by ", 8
# What only a person can say about a CI, in this order on its page.
LINES = ("purpose","owner","stands","place","copy")


def checked(classes, attributes):
    """The leading facts by the name of the class. A list that cannot be shown is refused when the program starts."""
    found = {}
    for key,row in classes.items():
        lead = row.get("lead",[])
        if len(lead) > MOST or len(set(lead)) != len(lead) or set(lead)-set(attributes):
            raise ValueError(f"The class {key} may lead with up to {MOST} different attributes of the model.")
        if "lead" in row:
            found[row["label"]] = lead
    return found


LEADS = checked(CATALOG["classes"],LISTED)


def lead(classes, category):
    """A class without a list takes the one of the class above it."""
    return next((LEADS[c] for c in parents(classes,category) if c in LEADS),[])


def first(classes, category, names):
    """The same facts, the leading ones first and in their order."""
    order = {k:n for n,k in enumerate(lead(classes,category))}
    return sorted(names,key=lambda k:(order.get(k,MOST),k))


def described(text):
    """Whether somebody wrote what it is for. A word such as "ok" says nothing, and neither does the name of a tool."""
    return len((text or "").strip()) >= SHORT and not text.startswith(REPORTED)


def foot(state, key):
    """What carries it in the end: from a virtual machine to its host."""
    seen = {key}
    while (on := [k for k in carriers(state,key) if k not in seen]):
        key = on[0]
        seen.add(key)
    return key


def joined(found, more):
    """The lines of the core with those of the features. One that knows more takes the place of the core's, one that no page knows is left out."""
    for rows in more.values():
        said = [r["what"] for r in rows]
        found = [r for r in found if r["what"] not in said]+[r for r in rows if r["what"] in LINES]
    return sorted(found,key=lambda r:LINES.index(r["what"]))


def missing(db, tenant, state, key):
    """What only a person can say about this CI. At most five lines, each closed at one place."""
    from articles import directory
    from duties import finder_of
    from locations import homeless
    import backups
    import handover
    import networks
    row = state["item"][key]
    if retired(state,key):
        return []
    found = []
    if not described(row["reason"]):
        found.append(dict(what="purpose",title="What it is for",says="Nobody wrote it down"))
    entries = directory(db,tenant)
    # Somebody was asked already: then only the answer is missing, and Ownership says from whom.
    if not finder_of(db,tenant,state).item(key)[0] and not any(key in items and r["duty"] == "owner" for r,items in handover.asks(handover.read(db,tenant),state,entries)):
        found.append(dict(what="owner",title="Who looks after it",says="Questions go to the administrators until then"))
    on = carriers(state,key)
    if on and not row["place"] and "Software" not in parents(state["class"],row["category"]) and (lost := [k for k in map(lambda k:foot(state,k),on) if k in homeless(state)]):
        name = state["item"][lost[0]]["name"]
        found.append(dict(what="stands",title="Where it stands",says=f"It stands where {name} stands, and nobody recorded that yet",item=lost[0],name=name))
    # The address says it, if its network has a location.
    said = next(iter(networks.suggested(db,tenant,state,key)),None)
    if key in homeless(state):
        found.append(dict(what="place",title="Where it stands",says=f"Its address belongs to the network {said['network_name']}, and that is in {said['place_name']}" if said else "Needed when somebody has to go there",where=said))
    elif said:
        found.append(dict(what="place",title="Where it stands",says=f"Recorded in {said['here']}, but its address belongs to the network {said['network_name']} in {said['place_name']}",where=said))
    # A program is copied together with its machine, so the question stands there.
    carried = "Software" in parents(state["class"],row["category"]) and any(
        e["active"] and e["name"] == "runs-on" and e["subject"] == key for e in state["relation"].values())
    if not carried and backups.for_agent(db,tenant,state,key)["status"] in ("gap","left out"):
        found.append(dict(what="copy",title="Its backup",says="No backup is known"))
    return joined(found,extensions.ask("missing",db,tenant,state,key))


def register_ci_page(app, identity, connect):
    from fastapi.responses import FileResponse

    @app.get("/ci_page.js")
    def script(user=Depends(identity)):
        return FileResponse("ci_page.js",media_type="text/javascript")

    @app.get("/inventory/missing/{ref}")
    def still_missing(ref: str, user=Depends(identity)):
        # Who cannot change the CI is not asked.
        if not manager(user):
            return []
        with connect() as db:
            state = snapshot(db,user.tenant)
            resolve(state)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            # Who is responsible also decides who sees prices, so that stays with administrators.
            return [r for r in missing(db,user.tenant,state,ref) if r["what"] != "owner" or full(user)]
