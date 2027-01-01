"""One thing that was written down as two CIs. Fixed rules find them, a person decides, and one step joins them.

Only a clear sign counts: the same serial number, MAC address or uuid, or the same words in the name. A copy on another machine is a
thing of its own. What no rule can see, such as two different words for one thing, an assistant may point out. Joining moves everything to the one that a person keeps and retires the other. Nothing is deleted, and it can be restored."""
import re

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import attributes, still
import owned
from core import redundancy
from core.rights import manager
from core.inventory import RELATION_LABELS, Change, change, parents, retired, snapshot, write
from core.reconcile import KNOWN, LINK_ONLY, index_inventory

SURE = {"serial":"serial number","MAC":"MAC address","uuid":"uuid"}
# Words that only join a name with its place, as in "Mail on north-box".
JOINS = {"on","at","in","the","auf","på"}
# Parts and offerings may share a name with what they belong to.
NOT = {"Hardware component","Software component","Capability","Storage pool","service-offering","Proxy route","DNS record","Endpoint","IP address","Certificate"}
MOST = 50
# So many pairs of assistants may wait. More would be a pile and no help.
HINTS = 10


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
        self.told, self.listed = {}, {}
        for link in state["link"].values():
            if link.get("target"):
                self.told[link["target"]] = self.told.get(link["target"],0)+1
        for ref,link in state["link"].items():
            s = state["source"].get(ref)
            # What only leads to a thing or watches it says nothing about how many there are.
            if link.get("target") and s and s["source"] not in LINK_ONLY and s["source"] not in KNOWN:
                self.listed.setdefault(link["target"],{}).setdefault(s["source"],set()).add(s.get("instance") or "")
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

    def listed_apart(self, a, b, clear):
        """One tool lists both, each as a thing of its own. A cloned machine keeps its uuid and is still a second one. Two connections of one
        tool can see the same thing, such as a phone at two places, but then more than the name is the same."""
        one, two = self.listed.get(a,{}), self.listed.get(b,{})
        return any(one[s] & two[s] or not clear for s in one.keys() & two.keys())

    def order(self, a, b):
        """(stays, goes). The one that knows more stays: where it runs, what tools report about it, what it is connected with."""
        rank = lambda k:(-bool(self.hosts.get(k)),-self.told.get(k,0),-self.count.get(k,0),self.name(k).casefold(),k)
        return tuple(sorted((a,b),key=rank))


def usable(state, k):
    i = state["item"].get(k)
    return bool(i) and not retired(state,k) and not i.get("withdrawn") and i["category"] not in NOT


def pairs(state, apart=(), hints=()):
    """hints: what assistants pointed out, held to the same limits as the rules."""
    look, groups = Look(state), {}
    known = [k for k in state["item"] if usable(state,k)]
    for k in known:
        groups.setdefault(("name",look.bare(k)),[]).append(k)
    for (kind,value),keys in index_inventory(state).items():
        if kind in SURE:
            groups.setdefault((kind,value),[]).extend(k for k in keys if k in known)
    found = {}
    for (kind,_),keys in groups.items():
        # Three or more with one sign are a group of the same kind, or a sign that says little. A guess would be a coin toss.
        for a in keys if len(keys) == 2 else ():
            b = keys[1]
            if a == b or not look.kin(a,b) or look.copies(a,b):
                continue
            stays, goes = look.order(a,b)
            if (goes,stays) in apart or (stays,goes) in apart or look.listed_apart(a,b,kind in SURE):
                continue
            row = found.setdefault((goes,stays),dict(goes=goes,stays=stays,goes_name=look.name(goes),stays_name=look.name(stays),why=[]))
            why = "the same "+SURE[kind] if kind in SURE else "the same name" if look.name(a).casefold() == look.name(b).casefold() else "the same name, without the machine in it" if look.hosts.get(stays) and "Software" in look.families[stays] else "the same words in the name"
            if why not in row["why"]:
                row["why"].append(why)
    for h in hints:
        a, b = h["one"], h["other"]
        if usable(state,a) and usable(state,b) and look.kin(a,b) and not look.copies(a,b) and (a,b) not in apart and (b,a) not in apart:
            stays, goes = look.order(a,b)
            if (goes,stays) not in found:
                found[(goes,stays)] = dict(goes=goes,stays=stays,goes_name=look.name(goes),stays_name=look.name(stays),why=[],hint=dict(by=h["program"],reason=h["reason"]))
    return sorted(found.values(),key=lambda p:("hint" in p,p["goes_name"].casefold(),p["goes"]))[:MOST]


def kept(db, tenant):
    """What a person said about two things already, on this page or on the older one."""
    from core.shared_graph import latest
    said = {(r["old"],r["new"]) for r in db.execute("SELECT DISTINCT old,new FROM kept_apart WHERE tenant=%s",(tenant,))}
    return said | {(r["source"][5:],r["target"][5:]) for r in latest(db,tenant).values() if r["type"] == "identity" and r["name"] == "distinct identities" and r["active"] and r["source"].startswith("item:")}


def open_pairs(db, tenant, state):
    return pairs(state,kept(db,tenant),db.execute("SELECT one,other,reason,program FROM same_hint WHERE tenant=%s ORDER BY id",(tenant,)).fetchall())


def waiting(db, tenant, state):
    if n := len(open_pairs(db,tenant,state)):
        yield dict(key="same:twice",version=n,title="Written down twice?",why="Records that may be the same have no owner yet",count=n,page="Identity review",administrators=True,stays=True,
                   ask=f"{n} {'pair of CIs looks' if n == 1 else 'pairs of CIs look'} like the same thing. Join them, or say that both are needed.")


def point(connect, tenant, person, program, a, b, reason):
    """An assistant points out that two CIs are the same. It is held to the limits of the rules, and a person decides on the page."""
    reason = reason.strip()
    if a == b:
        raise HTTPException(422,"Name two different CIs.")
    if not 1 <= len(reason) <= 300:
        raise HTTPException(422,"Say in 1 to 300 characters why they are the same.")
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(tenant,))
        state = snapshot(db,tenant)
        for k in (a,b):
            if k not in state["item"]:
                raise HTTPException(404,"There is no CI with this ID. Use search to find it.")
            if retired(state,k):
                raise HTTPException(422,f"“{state['item'][k]['name']}” is retired already.")
        look, apart, names = Look(state), kept(db,tenant), f"“{state['item'][a]['name']}” and “{state['item'][b]['name']}”"
        if (a,b) in apart or (b,a) in apart:
            raise HTTPException(409,f"A person said already that {names} are two different things.")
        if not usable(state,a) or not usable(state,b):
            raise HTTPException(422,"Parts, offerings and names cannot be joined.")
        if not look.kin(a,b):
            raise HTTPException(422,f"{names} are of two kinds: {look.families[a][-1]} and {look.families[b][-1]}. One can depend on the other, but they are not the same.")
        if look.copies(a,b):
            raise HTTPException(422,f"{names} run on two machines, so they are two installations.")
        waiting = open_pairs(db,tenant,state)
        if any({p["goes"],p["stays"]} == {a,b} for p in waiting):
            return dict(status="known",note="These two wait for a decision already.")
        if sum("hint" in p for p in waiting) >= HINTS:
            raise HTTPException(409,f"{HINTS} pairs from assistants wait already. A person has to decide about them first.")
        db.execute("INSERT INTO same_hint(tenant,one,other,reason,program,actor) VALUES (%s,%s,%s,%s,%s,%s)",(tenant,*sorted((a,b)),reason,program or "An assistant",person))
    return dict(status="waiting",note="Nothing is joined. A person sees both side by side under My tasks → Reconciliation, with what would move, and decides there.")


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


def about(db, tenant, key):
    """Articles that are linked to it."""
    return db.execute("""SELECT article,title FROM (SELECT DISTINCT ON (article) * FROM knowledge_revision WHERE tenant=%s
        ORDER BY article,revision DESC) a WHERE status<>'archived' AND links @> jsonb_build_array(jsonb_build_object('kind','item','ref',%s::text)) ORDER BY title""",(tenant,key)).fetchall()


def own_words(state, goes, stays):
    """(attributes only the one that goes has, those with another value on both). What a person or tool said later stays with its source."""
    mine, theirs = ({k:v for k,v in state["item"][x].get("fields",{}).items() if v not in ("",None)} for x in (goes,stays))
    return {k:v for k,v in mine.items() if k not in theirs}, {k:(v,theirs[k]) for k,v in mine.items() if k in theirs and theirs[k] != v}


def readable(field, value):
    return f"{attributes.LIST.get(field,{}).get('label',field)} {attributes.readable(value,attributes.LIST.get(field,{}))}"


def better(state, goes, stays):
    """(purpose, location) that the one that stays gets, because it has none that says something."""
    from ci_page import described
    a, b = state["item"][goes], state["item"][stays]
    return (a["reason"] if described(a["reason"]) and not described(b["reason"]) else ""), (a["placed"] if a["placed"] and not b["place"] else "")


def along(db, user, state, goes, stays):
    """What moves to the one that stays, next to the connections."""
    only, _ = own_words(state,goes,stays)
    purpose, place = better(state,goes,stays)
    own, twice = owned.for_item(db,user.tenant,state,goes,False), owned.written_twice(db,user.tenant,goes,stays)
    device = lambda a:f"What is written about the device “{a['name']}”. It is one device, so only the record “{twice['stays']['name']}” stays" if twice and twice["goes"]["record"] == a["record"] else f"The device {a['name']}"
    return [*(readable(k,v) for k,v in only.items()),*([f"The purpose “{purpose}”"] if purpose else []),*([f"The location {state['place'][place]['name']}"] if place else []),
            *(f"The article “{r['title']}”" for r in about(db,user.tenant,goes)),*(device(a) for a in own["devices"]),*(f"The contract {c['name']}" for c in own["contracts"]),
            *(f"What {state['source'][ref]['feed']} reports as “{state['source'][ref]['name']}”" for ref,link in state["link"].items() if link.get("target") == goes and ref in state["source"])]


def keeps(db, user, state, goes, stays):
    """What no rule can move. While something is left, a person has to look at it first. page: where that is."""
    from core.shared_graph import latest, live, today
    free = dict(state,relation={k:e for k,e in state["relation"].items() if goes not in (e["subject"],e["target"])},link={k:l for k,l in state["link"].items() if l.get("target") != goes})
    left = [dict(text=p["text"],page=p.get("page","")) for p in still.points(db,user.tenant,free,goes)]
    twice = owned.written_twice(db,user.tenant,goes,stays)
    if twice and not twice["one"]:
        left.append(dict(text=f"Each has a device of its own, {twice['goes']['name']} and {twice['stays']['name']}, and what is written about them does not fit one device. End the use of one of them.",page="Assets"))
    day, me = today(db), "item:"+goes
    if any(live(r,day) and me in (r.get("source"),r.get("target")) for r in latest(db,user.tenant).values()):
        left.append(dict(text="Somebody is responsible for it, or it is linked on the page Organization.",page="Organization"))
    return left


def said(state, edge):
    name = lambda k:state["item"][k]["name"]
    return f"{name(edge[0])} {RELATION_LABELS.get(edge[1],edge[1])} {name(edge[2])}"


def shown(db, user, state, pair):
    """A pair with everything that a person needs to decide."""
    look = Look(state)
    one = lambda k:dict(item=k,name=look.name(k),kind=state["item"][k]["category"],purpose=state["item"][k].get("reason",""),runs_on=sorted(look.name(h) for h in look.hosts.get(k,())),connections=look.count.get(k,0),tools=look.told.get(k,0))

    def way(goes, stays):
        both = own_words(state,goes,stays)[1]
        return dict(goes=one(goes),stays=one(stays),moves=[said(state,new) for _,new,there in moves(state,goes,stays) if new and not there],along=along(db,user,state,goes,stays),
                    differs=[dict(field=k,label=attributes.LIST.get(k,{}).get("label",k),mine=str(attributes.readable(a,attributes.LIST.get(k,{}))),theirs=str(attributes.readable(b,attributes.LIST.get(k,{})))) for k,(a,b) in both.items()],
                    left=keeps(db,user,state,goes,stays))
    # The first way is recommended. A person can turn it round.
    return dict(way(pair["goes"],pair["stays"]),why=pair["why"],hint=pair.get("hint"),other=way(pair["stays"],pair["goes"]))


def join(db, user, state, goes, stays, take=()):
    """Moves everything and retires the one that goes. All in one step, or nothing. take: attributes whose value comes from it."""
    from core import texts
    why, saved, it = f"The same as “{state['item'][stays]['name']}”, written down twice", [], state["item"][stays]
    note = f"“{state['item'][goes]['name']}” is the same as “{it['name']}”"
    only, both = own_words(state,goes,stays)
    if set(take)-set(both):
        raise HTTPException(409,"This changed meanwhile. The page shows the current state.")
    new, (purpose, place) = only | {k:both[k][0] for k in take}, better(state,goes,stays)
    for r in about(db,user.tenant,goes):
        texts.swap(db,user,r["article"],goes,stays,note)
    owned.merge(db,user,goes,stays)
    owned.move(db,user,state,goes,stays)
    for ref,link in state["link"].items():
        if link.get("target") == goes:
            write(db,user,"link",ref,{k:v for k,v in link.items() if k not in ("actor","observed","revision")}|dict(target=stays,action="link",reason=why))
    if new or purpose or place:
        change(db,user,state,Change(revision=state["revision"],kind="item",ref=stays,name=it["name"],category=it["category"],place=place or it["place"],fields=it["fields"]|new,reason=purpose or it["reason"]),None)
        state = snapshot(db,user.tenant)
    def save(edge, action):
        change(db,user,state,Change(revision=state["revision"],kind="relation",action=action,subject=edge[0],name=edge[1],target=edge[2],reason=why),None)
    for old,new,there in moves(state,goes,stays):
        save(old,"undo")
        if new and not there:
            save(new,""); saved.append(said(state,new))
    redundancy.joined(db,user,goes,stays)
    now = snapshot(db,user.tenant)
    change(db,user,now,Change(revision=now["revision"],kind="item",ref=goes,action="life",life="retired",reason=why),None)
    return saved


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    goes: str = Field(max_length=128)
    stays: str = Field(max_length=128)
    take: list[str] = Field(default_factory=list,max_length=80)


def beside(db, tenant, state, ref, facts):
    """Something that looks like the same thing, so that nobody misses on the page of a CI what is written there."""
    return dict(twin=next((dict(item=o,name=state["item"][o]["name"]) for p in open_pairs(db,tenant,state) if "hint" not in p and ref in (p["goes"],p["stays"])
                           for o in (p["goes"],p["stays"]) if o != ref),None))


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
        if not any({x["goes"],x["stays"]} == {p.goes,p.stays} for x in open_pairs(db,user.tenant,state)):
            raise HTTPException(409,"This changed meanwhile. The page shows the current state.")
        return state

    @app.post("/inventory/doubles/join")
    def together(p: Pair, user=Depends(identity)):
        with connect() as db:
            state = found(db,user,p)
            if left := keeps(db,user,state,p.goes,p.stays):
                raise HTTPException(422,"First: "+" ".join(x["text"] for x in left[:3]))
            saved = join(db,user,state,p.goes,p.stays,p.take)
        return dict(stays=state["item"][p.stays]["name"],retired=state["item"][p.goes]["name"],moved=saved)

    @app.post("/inventory/doubles/apart")
    def apart(p: Pair, user=Depends(identity)):
        """Two different things. The question does not come back for these two."""
        with connect() as db:
            found(db,user,p)
            db.execute("INSERT INTO kept_apart(tenant,old,new,actor) VALUES (%s,%s,%s,%s)",(user.tenant,p.goes,p.stays,user.subject))
        return dict(kept=True)
