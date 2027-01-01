"""One of several is enough: a person says that some of the CIs that something needs do the same work, and how many of them have to run.

Two of something are often no help, because both stand on the same switch, or nobody ever tried whether the second one takes over. So it is
never assumed. What follows from it is worked out in impact.py. Here it is only kept, checked and put into words."""
from datetime import date
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import impact, hours
from core.rights import manager

KIND, MOST, SHOWN = "redundancy", 10, 3
FIELDS = ("members","enough","by_itself","article","tried")


def refuse(status, text):
    raise HTTPException(status,text)


def read(db, tenant):
    """The groups that count now, for the snapshot of the inventory."""
    rows = db.execute("SELECT * FROM (SELECT DISTINCT ON (record) * FROM redundancy WHERE tenant=%s ORDER BY record,revision DESC) r WHERE NOT ended ORDER BY id",(tenant,)).fetchall()
    return {str(r["record"]):dict(subject=r["subject"],members=list(r["members"]),enough=r["enough"],by_itself=r["by_itself"],article=str(r["article"]) if r["article"] else "",
                                  tried=r["tried"].isoformat() if r["tried"] else "",revision=r["revision"],actor=r["actor"],at=r["recorded_at"]) for r in rows}


def needed(state, subject):
    """What it depends on directly, so what can be a member of a group."""
    return [e["target"] for e in state["relation"].values() if e["active"] and e["name"] == impact.ENOUGH and e["subject"] == subject]


def words(enough, of):
    return f"{'One' if enough == 1 else enough} of {of} {'is' if enough == 1 else 'are'} enough"


def shared(state, way, members, enough):
    """What takes so many of them with it that too few are left. First what is nearest."""
    order = [hours.reached(state,m)[1:] for m in members]
    seen = dict.fromkeys(k for row in zip(*(o+[None]*(max(map(len,order))-len(o)) for o in order)) for k in row if k and k not in members)
    return [k for k in seen if len(members)-sum(impact.stops_alone(way,k,m) for m in members) < enough]


def described(state):
    """Every group in words, by the CI that it belongs to. Whoever counts as no reserve is named, with why."""
    if not state["redundancy"]:
        return {}
    way, away, found = impact.ways(state), impact.resting(state,hours.beneath(state)), {}
    holds = {g["ref"]:g["able"] for g in way[1].values() if len(g["able"]) > g["enough"]}
    name = lambda k:state["item"].get(k,{}).get("name","A CI that is gone")

    def why(g, m):
        if m not in needed(state,g["subject"]):
            return "is retired, or not connected any more"
        return "is planned" if impact.unused(state,m) else "does not run all the time" if g["by_itself"] and m in away else ""
    for ref,g in state["redundancy"].items():
        if g["subject"] not in state["item"] or impact.retired(state,g["subject"]):
            continue
        # A person can start one that rests, but it cannot take over by itself.
        there = holds.get(ref,[])
        both = shared(state,way,there,g["enough"]) if there else []
        found.setdefault(g["subject"],[]).append(dict(ref=ref,revision=g["revision"],members=[dict(item=m,name=name(m),out=why(g,m)) for m in g["members"]],
            enough=g["enough"],by_itself=g["by_itself"],tried=g["tried"],article=g["article"],holds=bool(there),says=words(g["enough"],len(there or g["members"])),
            shared=[dict(item=k,name=name(k)) for k in both[:SHOWN]],more=max(0,len(both)-SHOWN),by=g["actor"],at=g["at"]))
    return found


def for_agent(state, ref):
    """The groups that a CI has or belongs to, for an assistant."""
    return [dict(id=g["ref"],revision=g["revision"],of=dict(id=subject,name=state["item"][subject]["name"]),says=g["says"],members=[dict(id=m["item"],name=m["name"],**({"counts_not":"It "+m["out"]} if m["out"] else {})) for m in g["members"]],
                 takes_over="By itself" if g["by_itself"] else "Somebody has to switch",tried=g["tried"] or "Never tried",counts=g["holds"],
                 fail_together=[s["name"] for s in g["shared"]]) for subject,groups in described(state).items() for g in groups if ref == subject or ref in {m["item"] for m in g["members"]}]


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    subject: str = Field(min_length=1,max_length=128)
    members: list[str] = Field(min_length=2,max_length=MOST)
    enough: int = Field(default=1,ge=1,lt=MOST)
    by_itself: bool = False
    article: UUID | None = None
    tried: date | None = None


class End(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0)


def check(db, tenant, state, g):
    """The rules for a group, the same for a page and for a suggestion."""
    from core.articles import published_title
    members = list(dict.fromkeys(g.members))
    if g.subject not in state["item"] or set(members)-set(needed(state,g.subject)):
        refuse(422,"Choose from what it depends on. Save a missing connection first.")
    if not g.enough < len(members):
        refuse(422,"Then all of them are needed, and there is no reserve. Choose more CIs or a smaller number.")
    if any(r["subject"] == g.subject and ref != str(g.record) and set(r["members"]) & set(members) for ref,r in state["redundancy"].items()):
        refuse(422,"One of them stands in another group of this CI already. Change that one.")
    if g.tried and g.tried > db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]:
        refuse(422,"The day on which it was tried cannot be in the future.")
    if g.article and not published_title(db,tenant,g.article):
        refuse(422,"Choose a published article.")
    return members


def keep(db, user, state, g, ended=False):
    """Saves one state of a group. A group that somebody changed meanwhile is not overwritten."""
    old = state["redundancy"].get(str(g.record)) if g.record else None
    if g.record and (not old or old["revision"] != g.revision or old["subject"] != g.subject):
        refuse(409,"Somebody changed this meanwhile. The page shows the current state.")
    members, record = g.members if ended else check(db,user.tenant,state,g), g.record or uuid4()
    db.execute("""INSERT INTO redundancy(tenant,record,revision,subject,members,enough,by_itself,article,tried,ended,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (user.tenant,record,(old["revision"] if old else 0)+1,g.subject,members,g.enough,g.by_itself,None if g.by_itself else g.article,g.tried,ended,user.subject))
    return str(record)


def of(state, ref, **values):
    """A saved group as the form of a change."""
    g = state["redundancy"][ref]
    return Group(**dict(dict(record=ref,revision=g["revision"],subject=g["subject"],**{k:g[k] or None if k in ("article","tried") else g[k] for k in FIELDS}),**values))


def joined(db, user, goes, stays):
    """Two CIs were one and the same. So the groups name the one that stays. If only one member is left, the group ends."""
    from core.inventory import snapshot
    state = snapshot(db,user.tenant)
    for ref,g in state["redundancy"].items():
        if goes in (g["subject"],*g["members"]):
            members = list(dict.fromkeys(stays if m == goes else m for m in g["members"]))
            subject = stays if g["subject"] == goes else g["subject"]
            fits = g["enough"] < len(members) and subject not in members
            db.execute("""INSERT INTO redundancy(tenant,record,revision,subject,members,enough,by_itself,article,tried,ended,actor)
                SELECT tenant,record,revision+1,%s,%s,enough,by_itself,article,tried,%s,%s FROM redundancy WHERE tenant=%s AND record=%s ORDER BY revision DESC LIMIT 1""",
                       (subject if fits else g["subject"],members if fits else g["members"],not fits,user.subject,user.tenant,ref))


# What an assistant suggests. proposals.py asks every kind of suggestion for the same functions.
def package(db, tenant, state, item, members, enough, by_itself, tried, article, reason):
    known = next((ref for ref,g in state["redundancy"].items() if g["subject"] == item and set(g["members"]) & set(members)),None)
    try:
        g = Group(record=known,revision=state["redundancy"][known]["revision"] if known else 0,subject=item,members=members,enough=enough,by_itself=by_itself,tried=tried,article=article)
    except ValueError:
        refuse(422,f"Name 2 to {MOST} CIs that do the same work, and how many of them have to run.")
    check(db,tenant,state,g)
    if known and all(getattr(of(state,known),k) == getattr(g,k) for k in FIELDS):
        refuse(422,"This is written down already.")
    return dict(kind=KIND,ref=item,action="",reason=reason,group=g.model_dump(mode="json"))


def may(rights, c):
    return rights.has("owner",c["ref"]) and all(rights.has("owner",m) for m in c["group"]["members"])


def involved(c):
    return [c["ref"],*c["group"]["members"]]


def title(state, c):
    return f"{words(c['group']['enough'],len(c['group']['members']))} for {state['item'][c['ref']]['name']}"


def rows(state, c, responsible=True):
    c = c["group"]
    return [["Do the same work",", ".join(state["item"][m]["name"] for m in c["members"])],["How many have to run",str(c["enough"])],
            ["Who takes over","Another one, by itself" if c["by_itself"] else "Somebody has to switch"],["Tried",c["tried"] or "Never"],
            ["What it changes","Rooksaga no longer says that everything stops when one of them does."]]


def warnings(db, tenant, state, c):
    c = c["group"]
    old = state["redundancy"].get(str(c["record"]))
    if c["record"] and (not old or old["revision"] != c["revision"]):
        return ["Somebody changed this since it was suggested. Reject it, and your assistant can suggest it again."]
    both = shared(state,impact.ways(state),[m for m in c["members"] if m in state["item"]],c["enough"])
    return [f"They fail together with {impact.named(state['item'][k]['name'] for k in both[:SHOWN])}. Then nothing takes over."] if both else []


def long(c):
    return False


def apply(db, user, c, author, account, note):
    from core.inventory import snapshot
    keep(db,user,snapshot(db,user.tenant),Group(**c["group"]))
    return c["ref"], None


def propose(connect, tenant, person, caller, item, members, enough, by_itself, tried, article, reason, evidence):
    """Which of the CIs that something needs do the same work, and how many of them have to run."""
    # proposals.py reads the inventory, and the inventory reads this file.
    from core.proposals import propose_pack
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:package(db,tenant,state,item,members,enough,by_itself,tried,article,why))


def register_redundancy(app, identity, connect):
    from fastapi.responses import FileResponse
    from core.inventory import snapshot

    def changing(db, user):
        if not manager(user):
            refuse(403,"Administrator required")
        # The same lock as for every change to the inventory.
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
        return snapshot(db,user.tenant)

    @app.get("/redundancy.js")
    def script(user=Depends(identity)):
        return FileResponse("redundancy.js",media_type="text/javascript")

    @app.get("/inventory/redundancy/{ref}")
    def show(ref: str, user=Depends(identity)):
        """The groups of a CI, and those that it is a member of."""
        with connect() as db:
            state, rows = snapshot(db,user.tenant), db.execute("SELECT * FROM redundancy WHERE tenant=%s AND subject=%s ORDER BY id DESC LIMIT 50",(user.tenant,ref)).fetchall()
        if ref not in state["item"]:
            refuse(404,"Unknown CI")
        groups, name = described(state), lambda k:state["item"].get(k,{}).get("name","A CI that is gone")
        past = [dict(at=r["recorded_at"],by=r["actor"],says=f"{impact.named(map(name,r['members']))}: "+("All of them are needed." if r["ended"] else words(r["enough"],len(r["members"]))+(", another one takes over by itself" if r["by_itself"] else ", somebody has to switch")+(f", seen to work on {r['tried']}." if r["tried"] else ", never tried."))) for r in rows]
        return dict(manager=manager(user),changes=past,own=groups.get(ref,[]),needs=sorted((dict(item=k,name=state["item"][k]["name"]) for k in needed(state,ref)),key=lambda n:n["name"].casefold()),
                    member=[dict(g,subject=dict(item=s,name=state["item"][s]["name"])) for s,rows in groups.items() for g in rows if ref in {m["item"] for m in g["members"]}])

    @app.post("/inventory/redundancy")
    def save(g: Group, user=Depends(identity)):
        with connect() as db:
            return dict(record=keep(db,user,changing(db,user),g))

    @app.post("/inventory/redundancy/{record}/end")
    def end(record: UUID, e: End, user=Depends(identity)):
        """All of them are needed again."""
        with connect() as db:
            state = changing(db,user)
            if str(record) not in state["redundancy"]:
                refuse(404,"There is no such group.")
            return dict(record=keep(db,user,state,of(state,str(record),revision=e.revision),ended=True))
