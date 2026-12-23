"""What could be affected if one item fails. The page, the API and later agents all use this one function.

An empty list is easily read as "safe to switch off". So every answer says how much it knows."""
from typing import Literal

from inventory import GUIDE, RELATION_LABELS, parents, retired

# yes: if the second item fails, the first one is affected. no: it is not. unclear: it depends, a person must check.
SPREAD = GUIDE["failure"]["relationships"]
# Classes whose effect runs through things the inventory does not describe, such as cables and routing.
UNMODELLED = set(GUIDE["failure"]["not_modelled"])
if set(SPREAD) != set(RELATION_LABELS) or not set(SPREAD.values()) <= {"yes","no","unclear"} or not UNMODELLED <= set(GUIDE["classes"]):
    raise RuntimeError("Failure rules and catalog disagree")

NOTES = {
    "affected": "These items depend on it, directly or through others. Check before acting.",
    "none recorded": "No confirmed link says that something depends on it. That is not proof that it can be switched off.",
    "not modelled": "The inventory does not describe what relies on this kind of item. The list can be incomplete.",
    "retired": "This item is retired. Its connections no longer count.",
}


def impact(state, ref):
    items = state["item"]
    incoming, uncertain = {}, {}
    for key,edge in state["relation"].items():
        if not edge["active"]:
            continue
        # A name from outside the catalog says nothing about failure, so a person must check it.
        effect = SPREAD.get(edge["name"],"unclear")
        if effect == "yes":
            incoming.setdefault(edge["target"],[]).append((key,edge))
        elif effect == "unclear":
            uncertain.setdefault(edge["target"],[]).append((key,edge,edge["subject"]))
            uncertain.setdefault(edge["subject"],[]).append((key,edge,edge["target"]))

    def step(key, edge):
        return dict(link=key,revision=edge["revision"],subject=edge["subject"],name=edge["name"],label=edge["label"],target=edge["target"])

    def result(key, path):
        return dict(item=key,name=items[key]["name"],category=items[key]["category"],
                    state=items[key].get("life",{}).get("state","active"),path=path)

    # The first path found is the shortest. Sorting keeps the answer the same every time.
    paths, queue = {ref:[]}, [ref]
    while queue:
        current = queue.pop(0)
        for key,edge in sorted(incoming.get(current,[]),key=lambda x:(items[x[1]["subject"]]["name"],x[0])):
            if edge["subject"] not in paths:
                paths[edge["subject"]] = paths[current]+[step(key,edge)]
                queue.append(edge["subject"])
    unclear = {}
    for current,path in paths.items():
        for key,edge,other in sorted(uncertain.get(current,[]),key=lambda x:x[0]):
            if other not in paths and other not in unclear:
                unclear[other] = path+[step(key,edge)]
    affected = [result(key,path) for key,path in paths.items() if key != ref]
    item = items[ref]
    if retired(state,ref):
        status = "retired"
    elif UNMODELLED & set(parents(state["class"],item["category"])):
        status = "not modelled"
    else:
        status = "affected" if affected else "none recorded"
    return dict(item=ref,name=item["name"],status=status,note=NOTES[status],revision=state["revision"],
                affected=affected,unclear=[result(key,path) for key,path in unclear.items()])


# From what people want down to what it stands on. An empty layer is not filled with guesses.
LAYERS = [("Business services",{"Business service"}),("Offerings",{"service-offering"}),("Technical services",{"Service"}),("Websites and access",{"Delivery"}),
          ("Applications",{"Software"}),("Machines",{"Compute"}),("Network",{"Network"})]


def needs(state, ref):
    """The other way round: what this item cannot do without, with the shortest path."""
    items, onward, uncertain, helped = state["item"], {}, {}, []
    for key,edge in state["relation"].items():
        if not edge["active"]:
            continue
        effect = SPREAD.get(edge["name"],"unclear")
        if effect == "yes":
            onward.setdefault(edge["subject"],[]).append((key,edge))
        elif effect == "unclear":
            for a,b in (("subject","target"),("target","subject")):
                uncertain.setdefault(edge[a],[]).append((key,edge,edge[b]))
        elif edge["target"] == ref:
            helped.append((edge["subject"],[(key,edge)]))
    paths, queue = {ref:[]}, [ref]
    while queue:
        current = queue.pop(0)
        for key,edge in sorted(onward.get(current,[]),key=lambda x:(items[x[1]["target"]]["name"],x[0])):
            if edge["target"] not in paths:
                paths[edge["target"]] = paths[current]+[(key,edge)]
                queue.append(edge["target"])
    unclear = {}
    for current,path in paths.items():
        for key,edge,other in sorted(uncertain.get(current,[]),key=lambda x:x[0]):
            if other not in paths:
                unclear.setdefault(other,path+[(key,edge)])
    return {k:p for k,p in paths.items() if k != ref}, unclear, {k:p for k,p in helped if k not in paths and k not in unclear}


def layers(state, ref, way):
    """One answer for the page: every record once, in its layer, with how sure the effect is and why."""
    items = state["item"]
    if way == "affects":
        told = impact(state,ref)
        rows = [dict(r,effect=e) for e,part in (("yes",told["affected"]),("unclear",told["unclear"])) for r in part]
        rows += [dict(item=e["target"],name=items[e["target"]]["name"],category=items[e["target"]]["category"],state=items[e["target"]].get("life",{}).get("state","active"),effect="no",
                      path=[dict(link=k,subject=ref,label=e["label"],target=e["target"])])
                 for k,e in state["relation"].items() if e["active"] and e["subject"] == ref and SPREAD.get(e["name"]) == "no" and e["target"] not in {r["item"] for r in rows}]
        note = told["note"]
    else:
        rows = [dict(item=k,name=items[k]["name"],category=items[k]["category"],state=items[k].get("life",{}).get("state","active"),effect=e,
                     path=[dict(link=key,subject=x["subject"],label=x["label"],target=x["target"]) for key,x in path])
                for e,part in zip(("yes","unclear","no"),needs(state,ref)) for k,path in part.items()]
        note = "What it needs, as far as confirmed links say so." if any(r["effect"] == "yes" for r in rows) else "No confirmed link says what it needs. That is not proof that it needs nothing."
    found = {}
    for r in rows:
        line = list(parents(state["class"],r["category"]))
        found.setdefault(next((name for name,classes in LAYERS if classes & set(line)),"Other"),[]).append(r)
    order = {"yes":0,"unclear":1,"no":2}
    names = {k:items[k]["name"] for r in rows for s in r["path"] for k in (s["subject"],s["target"])}
    return dict(item=ref,name=items[ref]["name"],way=way,note=note,revision=state["revision"],names=names,
                layers=[dict(name=name,rows=sorted(found[name],key=lambda r:(order[r["effect"]],len(r["path"]),r["name"].casefold(),r["item"]))) for name in [*(n for n,_ in LAYERS),"Other"] if name in found])


def register_impact(app, identity, connect):
    from fastapi import Depends, HTTPException
    from inventory import snapshot

    @app.get("/inventory/impact/{ref}")
    def show(ref:str,user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
        if ref not in state["item"]:
            raise HTTPException(404,"Unknown item")
        return impact(state,ref)

    @app.get("/inventory/layers/{ref}")
    def around(ref:str,way:Literal["needs","affects"]="needs",user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
        if ref not in state["item"]:
            raise HTTPException(404,"Unknown item")
        return layers(state,ref,way)
