"""One thing that was written down as two CIs. Fixed rules find them, a person decides, and one step joins them.

Only a clear sign counts: the same serial number, MAC address or uuid, or the same words in the name. A copy on another machine is a
thing of its own. Joining moves the connections and retires the CI that knows less. Nothing is deleted, and it can be restored."""
import re

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import attributes
import leaving
import owned
from integrations import manager
from inventory import RELATION_LABELS, Change, change, parents, retired, snapshot
from reconcile import index_inventory

SURE = {"serial":"serial number","MAC":"MAC address","uuid":"uuid"}
# Words that only join a name with its place, as in "Mail on north-box".
JOINS = {"on","at","in","the","auf","på"}
# Parts and offerings may share a name with what they belong to.
NOT = {"Hardware component","Software component","Capability","service-offering","Proxy route","DNS record","Endpoint","IP address","Certificate"}
MOST = 50


def active(state):
    return [e for e in state["relation"].values() if e["active"] and all(k in state["item"] for k in (e["subject"],e["target"]))]


def words(text):
    return [w for w in re.split(r"[\W_]+",text.casefold()) if w]


class Look:
    """The inventory, read once: who runs where, and the words of each name."""
    def __init__(self, state):
        self.state, self.edges, self.hosts, self.count = state, active(state), {}, {}
        for e in self.edges:
            for k in (e["subject"],e["target"]):
                self.count[k] = self.count.get(k,0)+1
            if e["name"] == "runs-on":
                self.hosts.setdefault(e["subject"],set()).add(e["target"])
        self.told = {}
        for link in state["link"].values():
            if link.get("target"):
                self.told[link["target"]] = self.told.get(link["target"],0)+1
        self.families = {k:list(parents(state["class"],i["category"])) if i["category"] in state["class"] else [i["category"]] for k,i in state["item"].items()}

    def name(self, key):
        return self.state["item"][key]["name"]

    def bare(self, key):
        """The name without the machine that a program runs on: “Mail on north-box” and “Mail” are the same words."""
        all_ = words(self.name(key))
        place = {w for h in self.hosts.get(key,()) for w in words(self.name(h))} if "Software" in self.families[key] else set()
        return "".join(w for w in all_ if w not in place and w not in JOINS) or "".join(all_)

    def kin(self, a, b):
        return self.families[a][-1] == self.families[b][-1]

    def copies(self, a, b):
        """Two programs on different machines are two installations."""
        one, two = self.hosts.get(a,set()), self.hosts.get(b,set())
        return bool(one and two and one != two)

    def order(self, a, b):
        """(stays, goes). The one that knows more stays: where it runs, what tools report about it, what it is connected with."""
        rank = lambda k:(-bool(self.hosts.get(k)),-self.told.get(k,0),-self.count.get(k,0),self.name(k).casefold(),k)
        return tuple(sorted((a,b),key=rank))


def pairs(state, apart=()):
    look, groups = Look(state), {}
    usable = [k for k,i in state["item"].items() if not retired(state,k) and not i.get("withdrawn") and i["category"] not in NOT]
    for k in usable:
        groups.setdefault(("name",look.bare(k)),[]).append(k)
    for (kind,value),keys in index_inventory(state).items():
        if kind in SURE:
            groups.setdefault((kind,value),[]).extend(k for k in keys if k in usable)
    found = {}
    for (kind,_),keys in groups.items():
        # Three or more with one sign are a group of the same kind, or a sign that says little. A guess would be a coin toss.
        for a in keys if len(keys) == 2 else ():
            b = keys[1]
            if a == b or not look.kin(a,b) or look.copies(a,b):
                continue
            stays, goes = look.order(a,b)
            if (goes,stays) in apart or (stays,goes) in apart:
                continue
            row = found.setdefault((goes,stays),dict(goes=goes,stays=stays,goes_name=look.name(goes),stays_name=look.name(stays),why=[]))
            why = "the same "+SURE[kind] if kind in SURE else "the same name" if look.name(a).casefold() == look.name(b).casefold() else "the same name, without the machine in it" if look.hosts.get(stays) and "Software" in look.families[stays] else "the same words in the name"
            if why not in row["why"]:
                row["why"].append(why)
    return sorted(found.values(),key=lambda p:(p["goes_name"].casefold(),p["goes"]))[:MOST]


def open_pairs(db, tenant, state):
    return pairs(state,{(r["old"],r["new"]) for r in db.execute("SELECT DISTINCT old,new FROM kept_apart WHERE tenant=%s",(tenant,))})


def moves(state, goes, stays):
    """What happens to each connection of the one that goes: (it, what takes its place or None, whether that is there already)."""
    there, result = {(e["subject"],e["name"],e["target"]) for e in active(state)}, []
    for e in active(state):
        if goes not in (e["subject"],e["target"]):
            continue
        old = (e["subject"],e["name"],e["target"])
        new = tuple(stays if x == goes else x for x in old)
        # "supports" says less than "depends on" the other way round, so it is not needed beside it.
        said = new in there or new[1] == "supports" and (new[2],"depends-on",new[0]) in there
        result.append((old,None if new[0] == new[2] else new,said))
        there.add(new)
    return result


def keeps(db, user, state, goes, stays):
    """What hangs on the one that goes and is not moved here. While something is left, a person has to look at it first."""
    from shared_graph import latest, live, today
    free = dict(state,relation={k:e for k,e in state["relation"].items() if goes not in (e["subject"],e["target"])})
    left = [p["text"] for p in leaving.points(db,user.tenant,free,goes)]
    own = owned.for_item(db,user.tenant,state,goes,False)
    left += [f"The asset {a['name']} is in use for it." for a in own["devices"]]+[f"The contract {c['name']} pays for it." for c in own["contracts"]]
    left += [f"The article “{r['title']}” is about it." for r in db.execute("""SELECT title FROM (SELECT DISTINCT ON (article) * FROM knowledge_revision WHERE tenant=%s
        ORDER BY article,revision DESC) a WHERE status<>'archived' AND links @> jsonb_build_array(jsonb_build_object('kind','item','ref',%s::text)) ORDER BY title""",(user.tenant,goes)).fetchall()]
    day, me = today(db), "item:"+goes
    if any(live(r,day) and me in (r.get("source"),r.get("target")) for r in latest(db,user.tenant).values()):
        left.append("Somebody is responsible for it, or it is linked on the page Organization.")
    mine, theirs = state["item"][goes], state["item"][stays]
    left += [f"Only here: {attributes.LIST.get(k,{}).get('label',k)} {attributes.readable(v,attributes.LIST.get(k,{}))}." for k,v in mine.get("fields",{}).items() if v not in ("",None) and theirs.get("fields",{}).get(k) != v]
    return left


def said(state, edge):
    name = lambda k:state["item"][k]["name"]
    return f"{name(edge[0])} {RELATION_LABELS.get(edge[1],edge[1])} {name(edge[2])}"


def shown(db, user, state, pair):
    """A pair with everything that a person needs to decide."""
    look, goes, stays = Look(state), pair["goes"], pair["stays"]
    one = lambda k:dict(item=k,name=look.name(k),kind=state["item"][k]["category"],purpose=state["item"][k].get("reason",""),runs_on=sorted(look.name(h) for h in look.hosts.get(k,())),connections=look.count.get(k,0),tools=look.told.get(k,0))
    plan = moves(state,goes,stays)
    return dict(goes=one(goes),stays=one(stays),why=pair["why"],moves=[said(state,new) for _,new,there in plan if new and not there],left=keeps(db,user,state,goes,stays))


def join(db, user, state, goes, stays):
    """Moves the connections and retires the one that goes. All in one step, or nothing."""
    why, saved = f"The same as “{state['item'][stays]['name']}”, written down twice", []
    def save(edge, action):
        change(db,user,state,Change(revision=state["revision"],kind="relation",action=action,subject=edge[0],name=edge[1],target=edge[2],reason=why),None)
    for old,new,there in moves(state,goes,stays):
        save(old,"undo")
        if new and not there:
            save(new,""); saved.append(said(state,new))
    now = snapshot(db,user.tenant)
    change(db,user,now,Change(revision=now["revision"],kind="item",ref=goes,action="life",life="retired",reason=why),None)
    return saved


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    goes: str = Field(max_length=128)
    stays: str = Field(max_length=128)


def register_doubles(app, identity, connect):
    @app.get("/inventory/doubles")
    def show(user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
            return dict(manager=manager(user),pairs=[shown(db,user,state,p) for p in open_pairs(db,user.tenant,state)] if manager(user) else [])

    def found(db, user, p):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
        state = snapshot(db,user.tenant)
        if not any((x["goes"],x["stays"]) == (p.goes,p.stays) for x in open_pairs(db,user.tenant,state)):
            raise HTTPException(409,"This changed meanwhile. The page shows the current state.")
        return state

    @app.post("/inventory/doubles/join")
    def together(p: Pair, user=Depends(identity)):
        with connect() as db:
            state = found(db,user,p)
            if left := keeps(db,user,state,p.goes,p.stays):
                raise HTTPException(422,"First: "+" ".join(left[:3]))
            saved = join(db,user,state,p.goes,p.stays)
        return dict(stays=state["item"][p.stays]["name"],retired=state["item"][p.goes]["name"],moved=saved)

    @app.post("/inventory/doubles/apart")
    def apart(p: Pair, user=Depends(identity)):
        """Two different things. The question does not come back for these two."""
        with connect() as db:
            found(db,user,p)
            db.execute("INSERT INTO kept_apart(tenant,old,new,actor) VALUES (%s,%s,%s,%s)",(user.tenant,p.goes,p.stays,user.subject))
        return dict(kept=True)
