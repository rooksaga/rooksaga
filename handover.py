"""Pass a task on, or ask somebody to look after something. Nobody gets a duty without saying yes.

Until the other one answers, it stays with the person who had it. What is agreed for longer becomes the normal
"accountable for" record, so there is still only one place that says who looks after an item."""
from datetime import timedelta
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

import clock
import people
from auth import role
from integrations import manager
from inventory import retired, snapshot

# After that it is back with the person who passed it on.
WAIT = timedelta(days=7)
MOST = 50


def refuse(status, text):
    raise HTTPException(status,text)


def owner_choice(entry):
    """People, and groups that may answer for something. A group without a purpose is older than purposes."""
    return entry["active"] and (entry["kind"] == "user" or not entry.get("purposes") or "ownership" in entry["purposes"])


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
        if r["state"] == "linked" and (account not in roles or roles[account]["role"] != "reader"):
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


def asks(rows, state, entries):
    """Open questions whether somebody looks after something. Each is one task, also for several items."""
    for r in rows:
        items = [i for i in r["items"] if i in state["item"] and not retired(state,i)]
        if r["open"] and not r["task"] and items:
            yield r, items


def owners(db, tenant):
    """Active direct records per item: party to graph record."""
    from shared_graph import latest, live, today
    day, found = today(db), {}
    for r in latest(db,tenant).values():
        if r["type"] == "relationship" and r["name"] == "accountable for" and r["target"].startswith("item:") and live(r,day):
            found.setdefault(r["target"][5:],[]).append(r)
    return found


def settle(db, user, items, party, by, taker, note):
    """The agreed owner replaces the one before. There is one at a time."""
    from shared_graph import Record, save
    known = owners(db,user.tenant)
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
            save(db,user,Record(type="relationship",name="accountable for",source=source,target="item:"+item,evidence=agreed+(f": {note}" if note else ""),authority="Agreed between them",origin="declared"))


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
            state = snapshot(db,user.tenant)
            settle(db,user,[i for i in r["items"] if i in state["item"] and not retired(state,i)],r["party"],name(entries,r["person"]),name(entries,me),r["note"])
        db.execute("INSERT INTO handover_event(handover,answer,note,person,actor) VALUES (%s,%s,%s,%s,%s)",(record,a.answer,a.note,me,user.subject))
    return dict(saved=True)


def shown(db, tenant, r):
    """What a person has to see before they say yes. seen stands for exactly this content."""
    from articles import directory
    state, entries, known = snapshot(db,tenant), directory(db,tenant), owners(db,tenant)
    items = [dict(id=i,name=state["item"][i]["name"],now=", ".join(sorted(name(entries,o["source"][10:]) if o["source"].startswith("directory:") else "Somebody" for o in known.get(i,[]))))
             for i in r["items"] if i in state["item"] and not retired(state,i)]
    whole = dict(id=str(r["id"]),kind="care",what=f"{name(entries,r['party'])} looks after "+("this CI" if len(items) == 1 else f"these {len(items)} CIs"),
                 person=name(entries,r["party"]),said=r["note"],items=items)
    return whole | dict(seen=hashlib.sha256(json.dumps(whole,sort_keys=True).encode()).hexdigest()[:24])


def offer_self(connect, user, items, said):
    """The person told their own assistant that they look after something. It waits for their yes, like every handover."""
    from articles import directory
    from personal import actor
    said, items = " ".join(said.split())[:300], list(dict.fromkeys(items))
    if not said or "\0" in said:
        refuse(422,"Give the words of the person.")
    if not 1 <= len(items) <= 20:
        refuse(422,"Name 1 to 20 CIs by their ID. Find them with search.")
    if not manager(user):
        refuse(403,"Only the assistant of an administrator can suggest this. Others ask on the page of the CI.")
    with connect() as db:
        people.lock(db,user.tenant)
        state, entries, person = snapshot(db,user.tenant), directory(db,user.tenant), people.person_of(db,user)
        me = person and str(person["id"])
        if not me or not owner_choice(entries[me]) or me not in able(db,user.tenant):
            refuse(403,"The sign-in of your person is not connected to a user record yet. An administrator does this on the People page.")
        if any(i not in state["item"] or retired(state,i) for i in items):
            refuse(422,"Choose CIs that are not retired. Find them with search.")
        known = owners(db,user.tenant)
        left = [i for i in items if not [o["source"] for o in known.get(i,[])] == ["directory:"+me]]
        if not left:
            return dict(status="known",note="Your person looks after "+("it" if len(items) == 1 else "all of them")+" already. Nothing to decide.")
        rows = read(db,user.tenant)
        # The same request twice, for example after a lost answer, is one question.
        again = next((r for r in rows if r["open"] and not r["task"] and r["actor"] == actor(user.subject) and r["party"] == me and set(r["items"]) == set(left)),None)
        if not again:
            if any(set(i) & set(left) for r,i in asks(rows,state,entries)):
                refuse(409,"Somebody was asked already whether they look after one of these. It waits for their answer.")
            key = uuid4()
            db.execute("INSERT INTO handover(id,tenant,items,party,person,note,actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",(key,user.tenant,left,me,me,said,actor(user.subject)))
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
    if not manager(user):
        refuse(403,"Administrator required")
    return answered(connect,user,record,Answer(answer=answer,note=note),same)


class New(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    task: str = Field(default="",max_length=300)
    version: str = Field(default="",max_length=100)
    items: list[str] = Field(default_factory=list,max_length=MOST)
    party: UUID | None = None
    # From now on, not only this once.
    lasting: bool = False
    note: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    answer: str = Field(pattern="^(yes|no|withdrawn)$")
    note: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


def register_handover(app, identity, connect):
    from articles import directory, scopes
    import tasks

    def owns(db, tenant, entries, me, items):
        """Whether the person is the recorded owner of all of these, alone or in a group."""
        known = owners(db,tenant)
        return bool(me) and all(any(me in tasks.members(entries,r["source"][10:]) for r in known.get(i,[]) if r["source"].startswith("directory:")) for i in items)

    @app.get("/handover.js")
    def script(user=Depends(identity)):
        return FileResponse("handover.js",media_type="text/javascript")

    @app.get("/handover/choices")
    def choices(user=Depends(identity)):
        """Who can be asked: people who can sign in here, and groups with at least one of them."""
        with connect() as db:
            entries, linked, person = directory(db,user.tenant), able(db,user.tenant), people.person_of(db,user)
        me = person and str(person["id"])
        return sorted((dict(id=k,name=e["name"],kind=e["kind"],me=k == me) for k,e in entries.items() if owner_choice(e) and tasks.members(entries,k) & linked),key=lambda r:(r["kind"],r["name"].casefold()))

    @app.get("/handover/item/{ref}")
    def looks_after(ref:str,user=Depends(identity)):
        with connect() as db:
            state, entries = snapshot(db,user.tenant), directory(db,user.tenant)
            if ref not in state["item"]:
                refuse(404,"Unknown CI")
            me = people.person_of(db,user)
            finder = tasks.Finder(state,entries,scopes(db,user.tenant),tasks.recorded_owners(db,user.tenant))
            party, why = (None,"") if retired(state,ref) else finder.item(ref)
            back, waits = tasks.fallback(db,user.tenant), [r for r,items in asks(read(db,user.tenant),state,entries) if ref in items]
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
            if party and not (party in entries and owner_choice(entries[party]) and tasks.members(entries,party) & linked):
                refuse(422,"Choose somebody who can sign in here and save something.")
            items = list(dict.fromkeys(n.items))
            if n.task:
                if not me:
                    refuse(409,"Your sign-in is not connected to a user record yet. An administrator does this on the People page.")
                t = next((t for t in tasks.waiting(db,user)[0] if t["key"] == n.task and t["mine"] and not t["offer"]),None)
                if not t or t["version"] != n.version:
                    refuse(409,"This task changed or is already done. The list shows the current state.")
                if t["kind"] in ("sign-in","identity","care","lookup","question") or t["passed"]:
                    refuse(422,"This task cannot be passed on.")
                if party == me:
                    refuse(422,"That is you. Choose somebody else.")
                if n.items or n.lasting and not (party and t.get("item")):
                    refuse(422,"Only the care for a CI can be passed on for longer.")
                items = [t["item"]] if n.lasting else []
            elif not party or not items:
                refuse(422,"Choose what it is about and who should look after it.")
            if any(i not in state["item"] or retired(state,i) for i in items):
                refuse(422,"Choose CIs that are not retired.")
            if items and not boss and not owns(db,user.tenant,entries,me,items):
                refuse(403,"Only the person who looks after it, or an administrator, can pass it on for longer.")
            if any(set(i) & set(items) for r,i in asks(read(db,user.tenant),state,entries)):
                refuse(409,"Somebody was asked already. Wait for the answer, or take the question back.")
            key = uuid4()
            db.execute("INSERT INTO handover(id,tenant,task,version,items,party,person,note,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (key,user.tenant,n.task,n.version,items,party,me,n.note,user.subject))
            # Who chooses themselves has said yes with it. Nobody is asked, and it is saved like every other answer.
            mine = bool(me) and party == me
            if mine:
                settle(db,user,items,me,name(entries,me),name(entries,me),n.note)
                db.execute("INSERT INTO handover_event(handover,answer,note,person,actor) VALUES (%s,'yes','',%s,%s)",(key,me,user.subject))
        return dict(id=key,yours=mine)

    @app.post("/handover/{record}")
    def answer(record:UUID,a:Answer,user=Depends(identity)):
        return answered(connect,user,record,a)
