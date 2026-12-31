"""What could be affected if one item fails. The page, the API and later agents all use this one function.

An empty list is easily read as "safe to switch off". So every answer says how much it knows."""
from typing import Literal

import extensions
import hours
from care import state_of
from inventory import GUIDE, OUTSIDE, RELATION_LABELS, parents, retired, unused
import week
from rights import manager

# yes: if the second item fails, the first one is affected. no: it is not. unclear: it depends, a person must check.
SPREAD = GUIDE["failure"]["relationships"]
# Classes whose effect runs through things the inventory does not describe, such as cables and routing.
UNMODELLED = set(GUIDE["failure"]["not_modelled"])
# "Part of" says nothing about failure in general. These are built into the whole: without the device nobody reaches the pool.
BUILT_IN = set(GUIDE["failure"]["stops_with_the_whole"])
if set(SPREAD) != set(RELATION_LABELS) or not set(SPREAD.values()) <= {"yes","no","unclear"} or not UNMODELLED | BUILT_IN <= set(GUIDE["classes"]):
    raise RuntimeError("Failure rules and catalog disagree")

NOTES = {
    "affected": "These CIs depend on it, directly or through others. Check before acting.",
    "enough left": "Something needs it, and enough others do the same work. So nothing stops with it, as far as recorded.",
    "none recorded": "No confirmed link says that something depends on it. That is not proof that it can be switched off.",
    "not modelled": "The inventory does not describe what relies on this kind of CI. The list can be incomplete.",
    "retired": "This CI is retired. Its connections no longer count.",
    "planned": "This CI is planned and not in use yet, so nothing stops with it today.",
}


def spreads(state, edge):
    """Whether the subject of a link stops when its target fails: yes, no or unclear. Whoever follows a failure asks here."""
    if edge["name"] == "part-of" and BUILT_IN & set(parents(state["class"],state["item"][edge["subject"]]["category"])):
        return "yes"
    # A name from outside the catalog says nothing about failure, so a person must check it.
    return SPREAD.get(edge["name"],"unclear")


ENOUGH = "depends-on"    # The only connection that can be one of several.
WEEK = 7*24


def resting(state, under):
    """What is not there all the time, by itself or because of something it needs. Nobody can count on it."""
    def rests(item):
        plan = hours.plan_of(item)
        return state_of(item) in ("dormant","archived") or plan == week.ON_DEMAND or bool(plan and week.parse(plan)) and hours.weekly(plan) < WEEK
    found, over = [k for k,i in state["item"].items() if rests(i)], {}
    if found:
        for key,targets in under.items():
            for k in targets:
                over.setdefault(k,[]).append(key)
    seen = set(found)
    for key in found:
        new = [k for k in over.get(key,()) if k not in seen]
        seen |= set(new); found += new
    return seen


def several(state, planned=False):
    """Where some of several CIs are enough: the group for each pair of a CI and one that it needs. Only a person says that (redundancy.py).

    A member counts while its connection is in use. steady: those that are there all the time. A CI runs on them, and only one of them takes
    over by itself. A person can also start one that rests, so by hand every member can take over (able). If fewer than needed are steady,
    or no more are there than needed, each of them counts like every other connection."""
    if not state.get("redundancy"):
        return {}
    joined = {(e["subject"],e["target"]) for e in state["relation"].values() if e["active"] and e["name"] == ENOUGH}
    away, found = resting(state,hours.beneath(state)), {}
    for ref,g in state["redundancy"].items():
        there = [m for m in g["members"] if (g["subject"],m) in joined and (planned or not unused(state,m))]
        steady = [m for m in there if m not in away]
        if len(there) > g["enough"] <= len(steady):
            for m in there:
                found[g["subject"],m] = dict(ref=ref,members=there,steady=steady,able=steady if g["by_itself"] else there,enough=g["enough"],itself=g["by_itself"],tried=g["tried"],article=g["article"])
    return found


def ways(state, planned=False):
    """Everything needed to follow a failure: which connections it takes, which groups can stop it, and room for what alone() works out."""
    incoming = {}
    for key,edge in state["relation"].items():
        if edge["active"] and spreads(state,edge) == "yes" and (planned or not unused(state,edge["subject"]) and not unused(state,edge["target"])):
            incoming.setdefault(edge["target"],[]).append((key,edge))
    for rows in incoming.values():
        rows.sort(key=lambda x:(state["item"][x[1]["subject"]]["name"],x[0]))
    return incoming, several(state,planned), {}


def stopping(way, refs, gone=(), switched=False):
    """What stops when these stop, each with the shortest way there, and the groups in which enough others are left.

    gone: what does not run anyway, so it is no reserve. switched: as if somebody had switched over already where that is needed."""
    incoming, groups, _ = way
    paths, held, queue = {r:[] for r in refs}, {}, list(refs)
    left = lambda members:[m for m in members if m not in paths and m not in gone]
    while queue:
        current = queue.pop(0)
        for key,edge in incoming.get(current,()):
            subject, steps = edge["subject"], paths[current]+[(key,edge)]
            if subject in paths:
                continue
            group = groups.get((subject,current)) if edge["name"] == ENOUGH else None
            if group and len(left(group["able"] if switched else group["steady"])) >= group["enough"] and (group["itself"] or switched or current not in group["steady"]):
                held.setdefault((subject,group["ref"]),(group,steps))
                continue
            paths[subject] = steps
            queue.append(subject)
    kept = []
    for (subject,_),(group,steps) in held.items():
        if subject not in paths:
            itself = group["itself"] or len(left(group["steady"])) >= group["enough"] and not any(m in paths for m in group["steady"])
            kept.append(dict(group,item=subject,path=steps,itself=itself,left=left(group["steady"] if itself else group["able"]),lost=[m for m in group["able"] if m in paths or m in gone]))
    return paths, kept


def alone(way):
    """For every CI what stops it by failing alone. The same rule as in stopping(), for all of them in one go: each set is a number with one bit for each CI."""
    incoming, groups, known = way
    if known:
        return known
    plain, members = {}, {}
    for target,rows in incoming.items():
        for _,edge in rows:
            subject = edge["subject"]
            if (group := groups.get((subject,target))) and edge["name"] == ENOUGH:
                members.setdefault(subject,{})[group["ref"]] = group
            else:
                plain.setdefault(subject,set()).add(target)
    keys = sorted({*incoming,*plain,*members})
    bit = {k:1 << n for n,k in enumerate(keys)}
    fails, changed = dict(bit), True
    while changed:
        changed = False
        for key in (*plain,*members):
            now = fails[key]
            for k in plain.get(key,()):
                now |= fails[k]
            for group in members.get(key,{}).values():
                # How many of them may fail at once. more[n]: what takes more than n of them with it.
                more = [0]*((len(group["steady"])-group["enough"] if group["itself"] else 0)+1)
                for k in group["steady"]:
                    for n in range(len(more)-1,-1,-1):
                        more[n] |= fails.get(k,0) & (more[n-1] if n else -1)
                now |= more[-1]
            changed |= now != fails[key]
            fails[key] = now
    known.update(bit=bit,fails=fails)
    return known


def stops_alone(way, key, ref):
    """Whether ref stops when only key fails."""
    known = alone(way)
    return key == ref or bool(known["fails"].get(ref,0) & known["bit"].get(key,0))


def reasons(state, way, key, failing):
    """What of all this that fails takes the key with it, what lies deepest last. Of several where enough others are left, none is a reason."""
    others = set(failing)-{key}
    found = [k for k in hours.reached(state,key)[1:] if k in others]
    if not found or key not in stopping(way,sorted(others))[0]:
        return []
    return [k for k in found if stops_alone(way,k,key)] or found


def named(names, most=5):
    names = list(names)
    return ", ".join(names[:most])+(f" and {len(names)-most} more" if len(names) > most else "")


def impact(state, ref, later=False, down=()):
    """What stops with it today. What is planned is not in use yet: it is named under "later" and counts for nothing.

    later: as if everything planned were in use. Who answers for a planned CI follows from that, and never what stops.
    down: what does not run at that time either. It only matters where one of several is enough."""
    if later or not any(unused(state,k) for k in state["item"]):
        return follow(state,ref,True,down)
    today, then = follow(state,ref,False,down), follow(state,ref,True,down)
    known = {r["item"] for part in ("affected","unclear") for r in today[part]}
    rows = [r for r in then["affected"] if r["item"] not in known]
    if unused(state,ref):
        note = f"Once it is in use, it is needed by {named(r['name'] for r in rows)}." if rows else ""
        return today | dict(later=rows,later_note=note) | ({} if today["status"] == "retired" else dict(status="planned",note=NOTES["planned"]))
    return today | dict(later=rows,later_note=waits(r["name"] for r in rows if unused(state,r["item"])))


def waits(names):
    names = sorted(set(names),key=str.casefold)
    return f"Planned, not in use yet: {named(names)}." if names else ""


def keeps(state, group):
    """What becomes of a CI whose group lost a member, in one sentence."""
    name = lambda refs:named(state["item"][k]["name"] for k in refs)
    if not group["itself"]:
        return f"Stops until somebody switches to {name(group['left'])}."
    back = f" There is no reserve until {name(group['lost'])} {'is' if len(group['lost']) == 1 else 'are'} back." if group["lost"] and len(group["left"]) == group["enough"] else ""
    return f"Keeps running on {name(group['left'])}.{back}"


def follow(state, ref, planned, down=()):
    items, uncertain, way = state["item"], {}, ways(state,planned)
    for key,edge in state["relation"].items():
        if edge["active"] and spreads(state,edge) == "unclear" and (planned or not unused(state,edge["subject"]) and not unused(state,edge["target"])):
            uncertain.setdefault(edge["target"],[]).append((key,edge,edge["subject"]))
            uncertain.setdefault(edge["subject"],[]).append((key,edge,edge["target"]))

    def step(key, edge):
        return dict(link=key,revision=edge["revision"],subject=edge["subject"],name=edge["name"],label=edge["label"],target=edge["target"])

    def result(key, path, **more):
        return dict(item=key,name=items[key]["name"],category=items[key]["category"],
                    state=state_of(items[key]),path=path,**more)

    gone = set(stopping(way,down)[0])-{ref} if down else set()
    found, _ = stopping(way,[ref],gone)
    after, held = stopping(way,[ref],gone,True)
    paths = {k:[step(*s) for s in steps] for k,steps in found.items()}
    unclear = {}
    for current,path in paths.items():
        for key,edge,other in sorted(uncertain.get(current,[]),key=lambda x:x[0]):
            if other not in paths and other not in unclear:
                unclear[other] = path+[step(key,edge)]
    # Whatever runs again once somebody has switched says so.
    affected = [result(key,path,switch=key not in after) for key,path in paths.items() if key != ref]
    kept = [result(g["item"],[step(*s) for s in g["path"]],says=keeps(state,g),itself=g["itself"],enough=g["enough"],among=len(g["members"]),
                   left=g["left"],lost=g["lost"],tried=g["tried"],article=g["article"]) for g in held]
    item = items[ref]
    if retired(state,ref):
        status = "retired"
    elif UNMODELLED & set(parents(state["class"],item["category"])):
        status = "not modelled"
    else:
        status = "affected" if affected else "enough left" if kept else "none recorded"
    return dict(item=ref,name=item["name"],status=status,note=NOTES[status],revision=state["revision"],
                affected=affected,kept=kept,unclear=[result(key,path) for key,path in unclear.items()],later=[],later_note="")


# From what people want down to what it stands on: the order in which architects draw, too. The group gives a layer its colour.
# An empty layer is not filled with guesses. The first layer that fits counts, so what runs on a machine stands above the machines.
LAYERS = [("Business services",{"Business service"},"use"),("Offerings",{"service-offering"},"use"),("Technical services",{"Service"},"use"),
          ("Websites and access",{"Delivery"},"program"),("Applications",{"Software"},"program"),("Data",{"Data set"},"program"),("Virtual machines",{"Virtual machine","Container"},"machine"),
          ("Storage pools",{"Storage pool"},"machine"),("Machines",{"Compute"},"machine"),("Parts inside of machines",{"Hardware component"},"machine"),("Network",{"Network"},"network")]
ORDER, GROUPS = [name for name,_,_ in LAYERS]+["Other"], {name:group for name,_,group in LAYERS}


def layer_of(state, category):
    line = set(parents(state["class"],category))
    return next((name for name,classes,_ in LAYERS if classes & line),"Other")


def whereabouts(state):
    """Where each CI is, for the filter of a list. What stands somewhere, on its own or through what it runs on, is there (see stands() in inventory).
    A service stands nowhere itself. It is wherever something is that it needs, so it can be in several places. Almost everything needs
    something from outside, so that counts only if nothing needed stands at a place of one's own."""
    below, found = {}, {}
    for edge in state["relation"].values():
        if edge["active"] and spreads(state,edge) == "yes" and not retired(state,edge["target"]) and not unused(state,edge["target"]):
            below.setdefault(edge["subject"],set()).add(edge["target"])
    for ref,item in state["item"].items():
        if item["place"] or list(parents(state["class"],item["category"]))[-1] != "Service":
            found[ref] = [item["place"]] if item["place"] else []
            continue
        seen, queue, where = {ref}, [ref], set()
        for key in queue:
            for other in below.get(key,set())-seen:
                seen.add(other)
                # What stands somewhere says where. What that needs in turn can be far away and is its own matter.
                if state["item"][other]["place"]:
                    where.add(state["item"][other]["place"])
                else:
                    queue.append(other)
        found[ref] = sorted(where-{OUTSIDE} or where)
    return found


NOWHERE = "missing"


def spots(state, where, refs):
    """The locations to choose from on the map, each with how many CIs are there or further inside, and at the end those without one."""
    count = {}
    for ref in refs:
        for key in {p for w in where[ref] for p in parents(state["place"],w)} or {NOWHERE}:
            count[key] = count.get(key,0)+1
    path = lambda k:" / ".join(state["place"][p]["name"] for p in reversed(list(parents(state["place"],k))))
    named = [dict(id=k,name="Location missing" if k == NOWHERE else path(k),n=n) for k,n in count.items()]
    return sorted(named,key=lambda p:(p["id"] == NOWHERE,p["id"] == OUTSIDE,p["name"].casefold(),p["id"]))


def here(state, where, place):
    """What is at this location or further inside of it."""
    return {k for k,at in where.items() if (not at if place == NOWHERE else any(place in parents(state["place"],w) for w in at))}


def standing(state, where, ref):
    """The location in the box of a CI, in few words."""
    at = where[ref]
    return "" if not at else state["place"][at[0]]["name"] if len(at) == 1 else f"{len(at)} locations"


def needed_by(state, refs):
    """Everything that must work for these CIs, through any number of steps, without the CIs themselves."""
    below = {}
    for e in state["relation"].values():
        if e["active"] and spreads(state,e) == "yes" and not retired(state,e["target"]):
            below.setdefault(e["subject"],set()).add(e["target"])
    seen, queue = set(refs), list(refs)
    for key in queue:
        for other in below.get(key,set())-seen:
            seen.add(other)
            queue.append(other)
    return seen-set(refs)


def in_order(found):
    """Layers from the top to the bottom, without the empty ones."""
    return [dict(name=name,group=GROUPS.get(name,"other"),rows=found[name]) for name in ORDER if name in found]


def plugged(state):
    """Which port of which device each CI is plugged into, as far as a source named the port."""
    found = {}
    for e in state["relation"].values():
        if e["active"] and e.get("ports") and not retired(state,e["target"]):
            found.setdefault(e["subject"],[]).append(dict(item=e["target"],name=state["item"][e["target"]]["name"],ports=sorted(e["ports"])))
    return {k:sorted(v,key=lambda p:(p["name"].casefold(),p["item"])) for k,v in found.items()}


def said_of(state, key, product):
    """The names beside the one of the CI: the product it is an instance of, and what people call it."""
    return dict(product=(product or {}).get(key,""),called=str(state["item"][key]["fields"].get("also_called") or ""))


def numbers(counts, key):
    """What the features count for a CI, each number in a field with the id of its feature."""
    return {feature:found.get(key,0) for feature,found in (counts or {}).items()}


def landscape(state, counts=None, opens=None, devices=None, contracts=None, articles=None, place="", product=None):
    """With a location: what is there, and what it needs from elsewhere, marked as away. Everything in use, once, in its layer, with how many stop with it, what the features count for it, where people open it, which device it is, which contracts pay for it and which articles explain it."""
    found, stops, where = {}, hanging(state), whereabouts(state)
    there = here(state,where,place) if place else None
    # A list of gaps is no picture of a location, so nothing else stands beside it.
    away = needed_by(state,{k for k in there if not retired(state,k)}) if place and place != NOWHERE else set()
    for key,item in sorted(state["item"].items(),key=lambda x:(x[1]["name"].casefold(),x[0])):
        if not retired(state,key) and (there is None or key in there or key in away):
            found.setdefault(layer_of(state,item["category"]),[]).append(dict(item=key,name=item["name"],category=item["category"],stops=stops.get(key,0),**numbers(counts,key),opens=(opens or {}).get(key,[]),devices=(devices or {}).get(key,[]),contracts=(contracts or {}).get(key,[]),articles=(articles or {}).get(key,[]),at=standing(state,where,key),away=key in away,**said_of(state,key,product)))
    for rows in found.values():
        rows.sort(key=lambda r:r["away"])
    return in_order(found)


def beside(state, edge, current, ref):
    """Whether a "part of" link leads away from what is needed: to another part of a needed machine, or up to a group that a needed CI belongs to.

    What is part of a needed service or program can be the one that does the work, so it stays. Around the CI itself everything stays."""
    if edge["name"] != "part-of" or current == ref:
        return False
    return current == edge["subject"] or GROUPS.get(layer_of(state,state["item"][current]["category"])) in ("machine","network")


def needs(state, ref, planned=True):
    """The other way round: what this item cannot do without, with the shortest path. The last answer is what stands beside it.
    planned: also what is needed only once something planned is in use."""
    items, onward, uncertain, helped, left = state["item"], {}, {}, [], {}
    for key,edge in state["relation"].items():
        if not edge["active"]:
            continue
        reach = spreads(state,edge)
        if reach == "yes" and not planned and unused(state,edge["target"]):
            continue
        if reach == "yes":
            onward.setdefault(edge["subject"],[]).append((key,edge))
            if edge["name"] == "part-of":
                uncertain.setdefault(edge["target"],[]).append((key,edge,edge["subject"]))
        elif reach == "unclear":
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
            # What a needed proxy passes on to others belongs to them. Only its way to this chain matters here.
            if other in paths or edge["name"] == "routes-to" and edge["subject"] == current != ref:
                continue
            (left if beside(state,edge,current,ref) else unclear).setdefault(other,path+[(key,edge)])
    return ({k:p for k,p in paths.items() if k != ref}, unclear, {k:p for k,p in helped if k not in paths and k not in unclear},
            {k:p for k,p in left.items() if k not in unclear})


def way_in(state, paths, unclear, alone=()):
    """Everything that receives visitors before they arrive, up to the outermost, such as the content network in front of a proxy.

    needs() knows the last step before each machine. This one goes on from there. alone: the CIs whose names all lead past an outside
    service. Their proxy serves others through it, and drawn here it would be wrong."""
    before = {}
    for key,edge in state["relation"].items():
        if edge["active"] and edge["name"] == "routes-to" and not retired(state,edge["subject"]):
            before.setdefault(edge["target"],[]).append((key,edge))
    result = {}
    for ref,path in sorted(paths.items(),key=lambda p:len(p[1])):
        queue, seen = [(ref,path)], {ref}
        for current,steps in queue:
            for key,edge in sorted(before.get(current,[]),key=lambda x:x[0]):
                front = edge["subject"]
                outside = "Service" in parents(state["class"],state["item"][front]["category"])
                if front in seen or current != ref and outside and ref in alone:
                    continue
                seen.add(front)
                queue.append((front,steps+[(key,edge)]))
                if front not in paths and front not in unclear:
                    result.setdefault(front,steps+[(key,edge)])
    return result


def hanging(state):
    """How many CIs stop with each one, directly or through others."""
    way = ways(state)
    return {ref:len(stopping(way,[ref])[0])-1 for ref in way[0]}


def layers(state, ref, way, counts=None, opens=None, devices=None, alone=(), cdn=None, contracts=None, articles=None, place="", product=None):
    """One answer for the page: every record once, in its layer, with how sure the effect is and why."""
    items, left = state["item"], {}
    if way == "affects":
        told = impact(state,ref)
        rows = [dict(r,effect=e) for e,part in (("yes",told["affected"]),("unclear",told["unclear"]),("later",told["later"]),("kept",[k for k in told["kept"] if k["itself"]])) for r in part]
        rows += [dict(item=e["target"],name=items[e["target"]]["name"],category=items[e["target"]]["category"],state=state_of(items[e["target"]]),effect="no",
                      path=[dict(link=k,subject=ref,label=e["label"],target=e["target"])])
                 for k,e in state["relation"].items() if e["active"] and e["subject"] == ref and spreads(state,e) == "no" and e["target"] not in {r["item"] for r in rows}]
        note, later = told["note"], told["later_note"]
    else:
        yes, unclear, helped, left = needs(state,ref,False)
        soon = {k:p for k,p in needs(state,ref)[0].items() if k not in yes and k not in unclear}
        unclear |= way_in(state,{ref:[]}|yes,unclear,alone)
        rows = [dict(item=k,name=items[k]["name"],category=items[k]["category"],state=state_of(items[k]),effect=e,
                     path=[dict(link=key,subject=x["subject"],label=x["label"],target=x["target"]) for key,x in path])
                for e,part in zip(("yes","unclear","later","no"),(yes,unclear,soon,{k:p for k,p in helped.items() if k not in unclear and k not in soon})) for k,path in part.items()]
        later = waits(items[k]["name"] for k in soon if unused(state,k))
        note = "What it needs, as far as confirmed links say so." if any(r["effect"] == "yes" for r in rows) else "No confirmed link says what it needs. That is not proof that it needs nothing."
    found = {}
    for r in rows:
        found.setdefault(layer_of(state,r["category"]),[]).append(r)
    order, stops, sockets, where = {"yes":0,"kept":1,"unclear":2,"later":3,"no":4}, hanging(state), plugged(state), whereabouts(state)
    there = here(state,where,place) if place else None
    told = lambda k:dict(stops=stops.get(k,0),**numbers(counts,k),opens=(opens or {}).get(k,[]),devices=(devices or {}).get(k,[]),cdn=(cdn or {}).get(k,[]),contracts=(contracts or {}).get(k,[]),articles=(articles or {}).get(k,[]),plugged=sockets.get(k,[]),at=standing(state,where,k),away=there is not None and k not in there,**said_of(state,k,product))
    for r in rows:
        r.update(told(r["item"]))
    names = {k:items[k]["name"] for r in rows for s in r["path"] for k in (s["subject"],s["target"])}
    # Named and not drawn, so that nobody misses it and nobody takes it for something that is needed.
    beside_it = sorted((dict(item=k,name=items[k]["name"],part=items[p[-1][1]["subject"]]["name"],whole=items[p[-1][1]["target"]]["name"]) for k,p in left.items() if k not in {r["item"] for r in rows}),key=lambda x:(x["name"].casefold(),x["item"]))
    # Where some of several are enough: a sentence for each group, which connections belong to it, and a few words in each box.
    import redundancy
    there_, enough, member = {ref,*(r["item"] for r in rows)}, [], {}
    for s,groups in redundancy.described(state).items():
        for g in groups if s in there_ else ():
            own = {m["item"]:m["name"] for m in g["members"] if not m["out"]}
            if g["holds"] and there_ & own.keys():
                enough.append(dict(item=s,name=items[s]["name"],says=g["says"],members=list(own.values()),shared=[x["name"] for x in g["shared"]],
                                   links=[k for k,e in state["relation"].items() if e["active"] and e["name"] == ENOUGH and e["subject"] == s and e["target"] in own]))
                member |= dict.fromkeys(own,g["says"])
    strict = set(hours.needed(state,ref)) if enough and way == "needs" else ()
    for r in rows:
        r["reserve"] = "Keeps running without it" if r["effect"] == "kept" else member.get(r["item"],"Only one of several needs it") if strict and r["effect"] == "yes" and r["item"] not in strict else ""
    return dict(enough=enough,item=ref,places=spots(state,where,[k for k in items if not retired(state,k)]),place=place,name=items[ref]["name"],way=way,note=note,later=later,left=beside_it,revision=state["revision"],names=names,
                layer=layer_of(state,items[ref]["category"]),order=ORDER,of=GROUPS,**told(ref),
                layers=in_order({name:sorted(rows,key=lambda r:(order[r["effect"]],len(r["path"]),r["name"].casefold(),r["item"])) for name,rows in found.items()}))


def register_impact(app, identity, connect):
    from fastapi import Depends, HTTPException
    from inventory import snapshot

    def known(state, place):
        # A location that is gone chooses nothing, so that an old address still opens the map.
        return place if place == NOWHERE or place in state["place"] else ""
    from applications import products
    from dots import opened, stored
    from offerings import without
    from owned import behind, paid, records, today_of, uses
    from public_names import alone, through, told
    from quality import explaining

    @app.get("/inventory/landscape")
    def everything(place:str="",user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
            things, used = records(db,user.tenant), uses(db,user.tenant)
            where, place = whereabouts(state), known(state,place)
            return dict(place=place,places=spots(state,where,[k for k in state["item"] if not retired(state,k)]),layers=landscape(state,extensions.ask("map",db,user.tenant),opened(state,stored(db,user.tenant)),behind(things,used),paid(things,used,today_of(db),manager(user)),explaining(db,user.tenant,state),place,products(state,stored(db,user.tenant))))

    @app.get("/inventory/impact/{ref}")
    def show(ref:str,user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
        if ref not in state["item"]:
            raise HTTPException(404,"Unknown CI")
        return impact(state,ref)

    @app.get("/inventory/layers/{ref}")
    def around(ref:str,way:Literal["needs","affects"]="needs",place:str="",user=Depends(identity)):
        with connect() as db:
            state, counts, facts = snapshot(db,user.tenant), extensions.ask("map",db,user.tenant), stored(db,user.tenant)
            things, used, ways = records(db,user.tenant), uses(db,user.tenant), told(db,user.tenant,state)
            contracts, articles = paid(things,used,today_of(db),manager(user)), explaining(db,user.tenant,state)
            copies = without(db,user.tenant,state,ref) if way == "affects" and ref in state["item"] else ""
        if ref not in state["item"]:
            raise HTTPException(404,"Unknown CI")
        opens = opened(state,facts)
        found = layers(state,ref,way,counts,opens,behind(things,used),alone(ways),through(opens,ways),contracts,articles,known(state,place),products(state,facts))
        # What has a copy does not depend on it. That is an answer, and not a gap.
        return dict(found,note=copies) if copies and not any(r["effect"] == "yes" for rows in found["layers"] for r in rows["rows"]) else found
