"""Pass a task on, or ask somebody to look after something. Nobody gets a duty without saying yes.

Until the other one answers, it stays with the person who had it. What is agreed for longer becomes the normal
record of that duty, so there is still only one place that says who looks after an item."""
from datetime import timedelta
from typing import Literal
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

import clock
import people
from auth import role
from integrations import full, manager
from inventory import parents, retired, snapshot

# After that it is back with the person who passed it on.
WAIT = timedelta(days=7)
MOST = 50
# What somebody is asked to do: as a report, as a question, and what it brings.
CARE = {"owner":("looks after","look after","You would get the questions and decisions about"),"support":("helps with","help with","You would get what is wrong with"),
        "steward":("keeps the articles about","keep the articles about","You would get the articles and feedback about"),"library":("keeps the library","keep the library","You would get the articles that nobody else looks after in")}


def refuse(status, text):
    raise HTTPException(status,text)


def read(db, tenant):
    """The newest first."""
    rows = db.execute("""SELECT h.*,e.answer,e.note AS said,e.person AS answered_by,e.recorded_at AS answered_at,now()-h.recorded_at AS age
        FROM handover h LEFT JOIN handover_event e ON e.handover=h.id WHERE h.tenant=%s ORDER BY h.recorded_at DESC,h.id""",(tenant,)).fetchall()
    return [dict(r,party=r["party"] and str(r["party"]),person=r["person"] and str(r["person"]),answered_by=r["answered_by"] and str(r["answered_by"]),
                 open=not r["answer"] and bool(r["party"]) and (not r["task"] or r["age"] <= WAIT)) for r in rows]


def able(db, tenant):
    """People who can sign in and save something. Who only reads cannot take over a task."""
    from groups import latest_roles
    roles, found = latest_roles(db,tenant), set()
    for account,r in people.links(db,tenant).items():
        if r["state"] == "linked" and not r["chosen"] and (account not in roles or roles[account]["role"] != "reader"):
            found.add(str(r["person"]))
    return found


def name(entries, key):
    return entries[key]["name"] if key in entries else "An administrator"


def apply(tasks, rows, entries, linked, backup):
    """Changes who gets a task, for tasks that somebody passed on. Called after the normal rules."""
    from tasks import members
    newest = {}
    for r in rows:
        if r["task"]:
            newest.setdefault((r["task"],r["version"]),r)
    for t in tasks:
        r = newest.get((t["key"],t["version"]))
        t["offered"], t["offer"], t["passed"], t["refused"] = set(), None, None, None
        if not r or r["answer"] == "withdrawn":
            continue
        giver = name(entries,r["person"])
        if not r["party"]:
            t["people"], t["admins"] = backup-{r["person"]}, not backup-{r["person"]}
            t["why"] = f"{giver} says it belongs to somebody else"+(f": {r['note']}" if r["note"] else "")
        elif r["answer"] == "yes":
            t["people"], t["admins"] = {r["answered_by"]} & linked, False
            t["why"] = f"{giver} passed it on and {name(entries,r['answered_by'])} took it"
            t["admins"] = not t["people"]
        elif r["open"]:
            t["offered"] = members(entries,r["party"]) & linked
            t["offer"] = dict(id=str(r["id"]),by=giver,note=r["note"],lasting=bool(r["items"]))
            t["passed"] = dict(id=str(r["id"]),to=name(entries,r["party"]),by=r["person"],until=clock.day_of(r["recorded_at"]+WAIT))
        elif r["answer"] == "no":
            t["refused"] = name(entries,r["answered_by"])+" cannot do it"+(f": {r['said']}" if r["said"] else "")
        else:
            t["refused"] = name(entries,r["party"])+" did not answer for a week"


def about(state, duty, items, shelves=None):
    """What of this still exists: ID to name. A library stands beside the items, because it is no CI."""
    if duty == "library":
        return {i:shelves[i]["name"] for i in items if shelves and i in shelves and shelves[i]["active"]}
    return {i:state["item"][i]["name"] for i in items if i in state["item"] and not retired(state,i)}


def asks(rows, state, entries, shelves=None):
    """Open questions whether somebody looks after something. Each is one task, also for several items."""
    for r in rows:
        if r["open"] and not r["task"] and (items := about(state,r["duty"],r["items"],shelves)):
            yield r, items


def owners(db, tenant, duty="owner"):
    """Active direct records per item: party to graph record."""
    from duties import LINKS
    from shared_graph import latest, live, today
    day, found = today(db), {}
    for r in latest(db,tenant).values():
        if r["type"] == "relationship" and r["name"] == LINKS[duty] and r["target"].startswith("item:") and live(r,day):
            found.setdefault(r["target"][5:],[]).append(r)
    return found


def settle(db, user, duty, items, party, by, taker, note):
    """The agreed person or group replaces the one before. There is one at a time for each duty."""
    from duties import LINKS
    from shared_graph import Record, save
    if duty in ("steward","library"):
        return keeps(db,user,duty,items,party)
    known = owners(db,user.tenant,duty)
    source = "directory:"+party
    agreed = f"{by} asked, {taker} agreed" if by != taker else f"{taker} said so and confirmed it"
    for item in items:
        there = False
        for r in known.get(item,[]):
            if r["source"] == source and r["origin"] in ("declared","confirmed"):
                there = True
                continue
            save(db,user,Record(**{k:r[k] for k in Record.model_fields if k in r and k not in ("active","evidence")}|dict(active=False,evidence=f"Handed over. {agreed}")))
        if not there:
            save(db,user,Record(type="relationship",name=LINKS[duty],source=source,target="item:"+item,evidence=agreed+(f": {note}" if note else ""),authority="Agreed between them",origin="declared"))


def keeps(db, user, duty, items, party):
    """The steward of a service stands in its knowledge assignment, the one of a library in the library."""
    import articles
    import libraries
    if duty == "library":
        libraries.lock(db,user.tenant)
        for l in [l for k,l in libraries.libraries(db,user.tenant).items() if k in items and l["steward"] != party]:
            libraries.keep(db,user,l | dict(steward=party))
        return
    now = {s["service"]:s for s in articles.scopes(db,user.tenant).values() if not s["offering"]}
    for item in items:
        if str(now.get(item,{}).get("steward")) != party:
            articles.edit_scope(db,user,articles.Scope(service=item,revision=now.get(item,{}).get("revision",0),steward=party))


def left(db, tenant, duty, items, party):
    """Which of these somebody else has, or nobody."""
    import articles
    import libraries
    if duty == "library":
        have = {k:[l["steward"]] for k,l in libraries.libraries(db,tenant).items()}
    elif duty == "steward":
        have = {s["service"]:[str(s["steward"])] for s in articles.scopes(db,tenant).values() if not s["offering"]}
    else:
        have = {k:[r["source"][10:] for r in rows] for k,rows in owners(db,tenant,duty).items()}
    return [i for i in items if have.get(i) != [party]]


def answered(connect, user, record, a, check=None):
    """The one way to answer, on the page and on a card in a chat. check: looks again under the lock, before anything is saved."""
    from articles import directory
    import tasks
    with connect() as db:
        people.lock(db,user.tenant)
        r = next((r for r in read(db,user.tenant) if r["id"] == record),None)
        entries, person = directory(db,user.tenant), people.person_of(db,user)
        me = person and str(person["id"])
        if not r or not r["open"]:
            refuse(409,"This was answered already, or it is too long ago.")
        if a.answer == "withdrawn":
            if r["person"] != me and not manager(user):
                refuse(403,"Only the person who asked can take it back.")
        elif not me or me not in tasks.members(entries,r["party"]):
            refuse(403,"Somebody else was asked.")
        if check:
            check(db,r)
        if a.answer == "yes" and r["items"]:
            from libraries import libraries
            state = snapshot(db,user.tenant)
            settle(db,user,r["duty"],list(about(state,r["duty"],r["items"],libraries(db,user.tenant))),r["party"],name(entries,r["person"]),name(entries,me),r["note"])
        db.execute("INSERT INTO handover_event(handover,answer,note,person,actor) VALUES (%s,%s,%s,%s,%s)",(record,a.answer,a.note,me,user.subject))
    return dict(saved=True)


def shown(db, tenant, r):
    """What a person has to see before they say yes. seen stands for exactly this content."""
    from articles import directory
    from libraries import libraries
    state, entries, shelves = snapshot(db,tenant), directory(db,tenant), libraries(db,tenant)
    if r["duty"] == "library":
        now = lambda i:shelves[i]["steward"] and name(entries,shelves[i]["steward"]) or ""
    elif r["duty"] == "steward":
        from articles import scopes
        by = {s["service"]:str(s["steward"]) for s in scopes(db,tenant).values() if not s["offering"]}
        now = lambda i:name(entries,by[i]) if i in by else ""
    else:
        known = owners(db,tenant,r["duty"])
        now = lambda i:", ".join(sorted(name(entries,o["source"][10:]) if o["source"].startswith("directory:") else "Somebody" for o in known.get(i,[])))
    items = [dict(id=i,name=n,now=now(i)) for i,n in about(state,r["duty"],r["items"],shelves).items()]
    thing = "" if r["duty"] == "library" else "this CI" if len(items) == 1 else f"these {len(items)} CIs"
    whole = dict(id=str(r["id"]),kind="care",what=f"{name(entries,r['party'])} {CARE[r['duty']][0]} "+(thing or " and ".join(i["name"] for i in items)),
                 person=name(entries,r["party"]),said=r["note"],items=items)
    return whole | dict(seen=hashlib.sha256(json.dumps(whole,sort_keys=True).encode()).hexdigest()[:24])


def owns(db, tenant, entries, me, items):
    """Whether the person is the recorded owner of all of these, alone or in a group."""
    import tasks
    known = owners(db,tenant)
    return bool(me) and all(any(me in tasks.members(entries,r["source"][10:]) for r in known.get(i,[]) if r["source"].startswith("directory:")) for i in items)


def not_a_service(state, items):
    if any("Service" not in parents(state["class"],state["item"][i]["category"]) or state["item"][i].get("service") for i in items):
        return "A Knowledge steward is chosen for a service. Its CIs follow."


def allowed(db, user, state, entries, shelves, me, duty, items):
    """Whether this person may ask somebody for these, for longer. The same on the page and in a chat."""
    if len(about(state,duty,items,shelves)) != len(items):
        refuse(422,"Choose libraries that are in use." if duty == "library" else "Choose CIs that are not retired.")
    if duty == "steward" and (wrong := not_a_service(state,items)):
        refuse(422,wrong)
    if not manager(user) and (duty == "library" or not owns(db,user.tenant,entries,me,items)):
        refuse(403,"Only the person who looks after it, or an administrator, can pass it on for longer.")
    if any(r["duty"] == duty and set(i) & set(items) for r,i in asks(read(db,user.tenant),state,entries,shelves)):
        refuse(409,"Somebody was asked already. Wait for the answer, or take the question back.")


def whoever(connect, user):
    """The person behind this sign-in, for what they keep themselves."""
    with connect() as db:
        person = people.person_of(db,user)
    return person and str(person["id"])


def ask_other(connect, user, items, who, duty, said):
    """The person told their own assistant that somebody else should do it. Only that one can say yes, under My tasks."""
    from articles import directory
    from duties import fits
    from libraries import libraries
    from personal import actor
    import tasks
    said, items = " ".join(said.split())[:300], list(dict.fromkeys(items))
    if not said or "\0" in said:
        refuse(422,"Give the words of the person.")
    if not 1 <= len(items) <= 20:
        refuse(422,"Name 1 to 20 CIs by their ID. Find them with search.")
    with connect() as db:
        people.lock(db,user.tenant)
        state, entries, person = snapshot(db,user.tenant), directory(db,user.tenant), people.person_of(db,user)
        me, linked = person and str(person["id"]), able(db,user.tenant)
        choice = {k:e["name"] for k,e in entries.items() if fits(e,duty) and tasks.members(entries,k) & linked}
        found = [k for k,n in choice.items() if n.casefold() == who.strip().casefold()]
        if len(found) != 1:
            refuse(422,"Ask your person whom they mean. These can be asked: "+", ".join(sorted(choice.values(),key=str.casefold)[:30])+".")
        if found[0] == me:
            refuse(422,"That is your person. Leave who empty.")
        allowed(db,user,state,entries,libraries(db,user.tenant),me,duty,items)
        rest = left(db,user.tenant,duty,items,found[0])
        if not rest:
            return dict(status="known",note=f"{choice[found[0]]} does this already. Nothing to ask.")
        key = uuid4()
        db.execute("INSERT INTO handover(id,tenant,items,party,person,note,actor,duty) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(key,user.tenant,rest,found[0],me,said,actor(user.subject),duty))
        return dict(status="asked",**{k:v for k,v in shown(db,user.tenant,next(r for r in read(db,user.tenant) if r["id"] == key)).items() if k != "seen"},
                    note=f"{choice[found[0]]} was asked and answers under My tasks. Until then nothing changes.")


def offer_self(connect, user, items, said, duty="owner"):
    """The person told their own assistant that they look after something. It waits for their yes, like every handover."""
    from articles import directory
    from personal import actor
    said, items = " ".join(said.split())[:300], list(dict.fromkeys(items))
    if not said or "\0" in said:
        refuse(422,"Give the words of the person.")
    if not 1 <= len(items) <= 20:
        refuse(422,"Name 1 to 20 CIs by their ID. Find them with search.")
    if not full(user):
        refuse(403,"Nobody takes a responsibility themselves. An administrator gives it, or whoever looks after it now passes it on.")
    with connect() as db:
        people.lock(db,user.tenant)
        state, entries, person = snapshot(db,user.tenant), directory(db,user.tenant), people.person_of(db,user)
        me = person and str(person["id"])
        if not me or not entries[me]["active"] or me not in able(db,user.tenant):
            refuse(403,"The sign-in of your person is not connected to a user record yet. An administrator does this on the People page.")
        if any(i not in state["item"] or retired(state,i) for i in items):
            refuse(422,"Choose CIs that are not retired. Find them with search.")
        if duty == "steward" and (wrong := not_a_service(state,items)):
            refuse(422,wrong)
        rest = left(db,user.tenant,duty,items,me)
        if not rest:
            return dict(status="known",note="Your person "+CARE[duty][1]+" "+("it" if len(items) == 1 else "all of them")+" already. Nothing to decide.")
        rows = read(db,user.tenant)
        # The same request twice, for example after a lost answer, is one question.
        again = next((r for r in rows if r["open"] and not r["task"] and r["actor"] == actor(user.subject) and r["party"] == me and r["duty"] == duty and set(r["items"]) == set(rest)),None)
        if not again:
            if any(r["duty"] == duty and set(i) & set(rest) for r,i in asks(rows,state,entries)):
                refuse(409,"Somebody was asked already whether they look after one of these. It waits for their answer.")
            key = uuid4()
            db.execute("INSERT INTO handover(id,tenant,items,party,person,note,actor,duty) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(key,user.tenant,rest,me,me,said,actor(user.subject),duty))
            again = next(r for r in read(db,user.tenant) if r["id"] == key)
        return dict(status="waiting",**shown(db,user.tenant,again))


def exactly(connect, user, record, seen, answer, note):
    """An answer for what the own assistant asked, and only for exactly what was shown, on a card in a chat or behind its link."""
    from personal import actor
    def same(db, r):
        if r["actor"] != actor(user.subject) or r["person"] != r["party"]:
            refuse(403,"This is decided on the page.")
        if shown(db,user.tenant,r)["seen"] != seen:
            refuse(409,"Something changed since this was shown. Look at it again, or decide it under My tasks.")
    if not full(user):
        refuse(403,"Administrator required")
    return answered(connect,user,record,Answer(answer=answer,note=note),same)


class New(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    task: str = Field(default="",max_length=300)
    version: str = Field(default="",max_length=100)
    items: list[str] = Field(default_factory=list,max_length=MOST)
    party: UUID | None = None
    duty: Literal["owner","support","steward","library"] = "owner"
    # From now on, not only this once.
    lasting: bool = False
    note: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    answer: str = Field(pattern="^(yes|no|withdrawn)$")
    note: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


def register_handover(app, identity, connect):
    from articles import directory
    from duties import finder_of, fits
    from libraries import libraries
    import tasks

    @app.get("/handover.js")
    def script(user=Depends(identity)):
        return FileResponse("handover.js",media_type="text/javascript")

    @app.get("/handover/choices")
    def choices(duty:Literal["owner","support","steward","library"]="owner",user=Depends(identity)):
        """Who can be asked: people who can sign in here, and groups with at least one of them."""
        with connect() as db:
            entries, linked, person = directory(db,user.tenant), able(db,user.tenant), people.person_of(db,user)
        me = person and str(person["id"])
        return sorted((dict(id=k,name=e["name"],kind=e["kind"],me=k == me) for k,e in entries.items() if fits(e,duty) and tasks.members(entries,k) & linked),key=lambda r:(r["kind"],r["name"].casefold()))

    @app.get("/handover/item/{ref}")
    def looks_after(ref:str,user=Depends(identity)):
        with connect() as db:
            finder = finder_of(db,user.tenant)
            state, entries = finder.state, finder.entries
            if ref not in state["item"]:
                refuse(404,"Unknown CI")
            me = people.person_of(db,user)
            party, why = (None,"") if retired(state,ref) else finder.item(ref)
            back, waits = tasks.fallback(db,user.tenant), [r for r,items in asks(read(db,user.tenant),state,entries) if ref in items and r["duty"] == "owner"]
            return dict(name=party and entries[party]["name"],here=bool(finder.here(ref)),why=why,fallback=name(entries,back) if back else "the administrators",
                        may_ask=manager(user) or role(user) != "reader" and owns(db,user.tenant,entries,me and str(me["id"]),[ref]),
                        waiting=[dict(id=str(r["id"]),to=name(entries,r["party"]),since=r["recorded_at"],mine=bool(me) and str(me["id"]) in tasks.members(entries,r["party"])) for r in waits])

    @app.post("/handover")
    def ask(n:New,user=Depends(identity)):
        if role(user) == "reader":
            refuse(403,"Reviewer role required")
        with connect() as db:
            people.lock(db,user.tenant)
            entries, person = directory(db,user.tenant), people.person_of(db,user)
            me, boss = person and str(person["id"]), manager(user)
            state, party = snapshot(db,user.tenant), n.party and str(n.party)
            linked = able(db,user.tenant)
            if party and not (party in entries and fits(entries[party],n.duty) and tasks.members(entries,party) & linked):
                refuse(422,"Choose somebody who can sign in here and save something.")
            items = list(dict.fromkeys(n.items))
            if n.task:
                if not me:
                    refuse(409,"Your sign-in is not connected to a user record yet. An administrator does this on the People page.")
                t = next((t for t in tasks.waiting(db,user)[0] if t["key"] == n.task and t["mine"] and not t["offer"]),None)
                if not t or t["version"] != n.version:
                    refuse(409,"This task changed or is already done. The list shows the current state.")
                if t["kind"] in ("sign-in","identity","care","lookup","question","source") or t["passed"]:
                    refuse(422,"This task cannot be passed on.")
                if party == me:
                    refuse(422,"That is you. Choose somebody else.")
                if n.duty != "owner":
                    refuse(422,"A task is passed on as it is.")
                if n.items or n.lasting and not (party and t.get("item")):
                    refuse(422,"Only the care for a CI can be passed on for longer.")
                items = [t["item"]] if n.lasting else []
            elif not party or not items:
                refuse(422,"Choose what it is about and who should look after it.")
            shelves = libraries(db,user.tenant)
            if items:
                allowed(db,user,state,entries,shelves,me,n.duty,items)
            key = uuid4()
            db.execute("INSERT INTO handover(id,tenant,task,version,items,party,person,note,actor,duty) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (key,user.tenant,n.task,n.version,items,party,me,n.note,user.subject,n.duty))
            # Who chooses themselves has said yes with it. Nobody is asked, and it is saved like every other answer.
            mine = bool(me) and party == me
            if mine:
                settle(db,user,n.duty,items,me,name(entries,me),name(entries,me),n.note)
                db.execute("INSERT INTO handover_event(handover,answer,note,person,actor) VALUES (%s,'yes','',%s,%s)",(key,me,user.subject))
        return dict(id=key,yours=mine)

    @app.post("/handover/{record}")
    def answer(record:UUID,a:Answer,user=Depends(identity)):
        return answered(connect,user,record,a)
