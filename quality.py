"""What is missing or out of date. The page, the overview and agents all get this one answer."""
from datetime import date

from fastapi import Depends

import noted
from core.autopilot import differs
from core.inventory import USES, parents, resolve, retired, snapshot
from core.responsible import members

class Guidance:
    """Which published articles explain an item: directly, through its offering, or through its class or place."""
    def __init__(self, state, articles):
        self.state, self.direct, self.near = state, {}, []
        for doc in articles:
            # Rules tell assistants how to suggest. They explain nothing to people.
            if doc.get("type") == "rules":
                continue
            refs = {l["ref"] for l in doc["links"] if l["kind"] == "item"}
            if doc["scope"]:
                refs.add(str(doc["scope"]).replace("-",""))
            for ref in refs:
                self.direct.setdefault(ref,[]).append(doc)
            above = {(l["kind"],l["ref"]) for l in doc["links"] if l["kind"] != "item" and l.get("inherit")}
            if above:
                self.near.append((above,doc))

    def of(self, key):
        """Pairs of article and whether it is about this very item."""
        found = {str(d["article"]):(d,True) for d in self.direct.get(key,[])}
        if self.near:
            item = self.state["item"][key]
            above = {("class",c) for c in parents(self.state["class"],item["category"])} | {("place",p) for p in parents(self.state["place"],item["place"])}
            for links,doc in self.near:
                if links & above:
                    found.setdefault(str(doc["article"]),(doc,False))
        return list(found.values())


def explaining(db, tenant, state):
    """The published articles about each item itself, for its box on the map. What applies to a whole class or place is not counted.

    The ones whose review is overdue come first."""
    from core.articles import COLUMNS, PUBLIC
    rows = db.execute(f"SELECT {COLUMNS} FROM ({PUBLIC}) a WHERE status='published'",(tenant,)).fetchall()
    rows.sort(key=lambda r:(not (r["overdue"] or r["expired"]),r["review_on"] or date.max,r["title"].casefold(),str(r["article"])))
    return {ref:[dict(article=str(d["article"]),title=d["title"],review_on=d["review_on"],overdue=d["overdue"] or d["expired"]) for d in docs]
            for ref,docs in Guidance(state,rows).direct.items()}


def boxes(db, user, state, facts):
    found = explaining(db,user.tenant,state)
    return dict(articles=lambda key:found.get(key,[]))


def changed_since(state, uses, key, when, cache):
    """Names of what changed on the item or anything it relies on, after the article was approved."""
    if key not in cache:
        seen, queue, events = {key}, [key], []
        while queue:
            at = queue.pop(0)
            item = state["item"][at]
            events.append((item["name"],item["observed"]))
            for edge in uses.get(at,[]):
                target = state["item"][edge["target"]]
                events.append((f"{item['name']} → {edge['label']} → {target['name']}",edge["observed"]))
                if edge["active"] and edge["name"] in USES and edge["target"] not in seen:
                    seen.add(edge["target"])
                    queue.append(edge["target"])
        cache[key] = events
    return [name for name,at in cache[key] if at > when]


def gaps(db, tenant, state=None):
    from core.articles import COLUMNS, PUBLIC, directory, reviewed, scopes
    if state is None:
        state = snapshot(db,tenant)
        resolve(state)
    docs = db.execute(f"SELECT {COLUMNS} FROM ({PUBLIC}) a WHERE status='published' ORDER BY title,article",(tenant,)).fetchall()
    entries, assigned, guidance = directory(db,tenant), scopes(db,tenant), Guidance(state,docs)
    uses, cache, changes = {}, {}, {}
    for edge in state["relation"].values():
        uses.setdefault(edge["subject"],[]).append(edge)
    missing, conflicts, unmapped, reviews = [], [], [], []
    seen_by_agents = noted.about(db,tenant)
    for key,item in sorted(state["item"].items(),key=lambda x:(x[1]["name"].casefold(),x[0])):
        about = guidance.of(key)
        for doc,_ in about:
            names = changed_since(state,uses,key,doc["recorded_at"],cache)
            changes.setdefault(str(doc["article"]),{}).update(dict.fromkeys(names))
        if retired(state,key):
            continue
        row = dict(item=key,name=item["name"],kind=state["class"][item["category"]]["name"])
        if not about:
            missing.append(row)
        for field,v in sorted(item["resolved"].items()):
            facts = [dict(source=f["feed"],value=f["value"],observed=f["observed"]) for f in v["facts"]]
            # An observation counts until somebody saved the fact again, for whatever reason.
            newer = [dict(source="Seen by an agent, "+o["where"],value=o["value"],observed=o["at"]) for o in seen_by_agents.get((key,field),[])
                     if differs(field,v["value"],o["value"]) and o["at"] > max((f["observed"] for f in v["facts"]),default=o["at"])]
            if v["conflict"] and not v["decided"] or newer:
                conflicts.append(dict(row,field=field,facts=facts+newer))
        if list(parents(state["class"],item["category"]))[-1] == "Service" and not any(
                e["active"] and e["name"] == "depends-on" for e in uses.get(key,[])):
            unmapped.append(row)
    for doc in docs:
        party = str(assigned[str(doc["scope"])]["effective"]) if doc["scope"] else doc["steward"]
        steward, reasons = entries.get(party), []
        if not steward or not steward["active"]:
            reasons.append("No active steward")
        elif not members(entries,party):
            reasons.append("No active group members")
        if doc["expired"]:
            reasons.append("Expired")
        if party != doc["steward"]:
            reasons.append("Steward changed")
        if changes.get(str(doc["article"])):
            reasons.append("Check changes to "+", ".join(changes[str(doc["article"])]))
        if doc["overdue"]:
            reasons.append(f"Review due {doc['review_on']}")
        if not doc["review_on"]:
            reasons.append("No review date")
        if doc["decision_id"] and not reviewed(db,tenant,doc["decision_id"]):
            reasons.append("Source interview changed")
        if reasons:
            reviews.append(dict(article=str(doc["article"]),name=doc["title"],revision=doc["revision"],reasons=reasons))
    return dict(reviews=reviews,missing=missing,conflicts=conflicts,unmapped=unmapped)


def lacks(found, state, where):
    """What is missing on each CI in use, in the words of the page Quality, for the filter of the list."""
    from ci_page import described
    result = {}
    for says,rows in (("No article explains it",found["missing"]),("Sources disagree",found["conflicts"]),("Nothing says what it needs",found["unmapped"])):
        for row in rows:
            if says not in result.setdefault(row["item"],[]):
                result[row["item"]].append(says)
    for key,item in state["item"].items():
        if not retired(state,key):
            more = [says for says,gone in (("No location",not where[key]),("No purpose",not described(item["reason"]))) if gone]
            result[key] = result.get(key,[])+more
    return result


def for_inventory(db, tenant, state, facts, where):
    """What is missing at each CI in the list."""
    found = lacks(gaps(db,tenant,state),state,where)
    return (lambda key,item:dict(lacks=found.get(key,[]))), {}


def register_quality(app, identity, connect):
    @app.get("/knowledge/gaps")
    def show(user=Depends(identity)):
        with connect() as db:
            return gaps(db,user.tenant)
