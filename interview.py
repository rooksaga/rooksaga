"""A question that somebody can answer in parts, put aside, pass on and take up again, on the page or through an assistant.

It uses the same questions, tasks and records as every other question. What is said counts for the things it was said
about and for nothing else, so "only the new ones" leaves the others open. Earlier words stay when somebody corrects them.
Two people who say different things are not averaged: both stay, until somebody who looks after it decides.
An assistant can write down an answer. It is a draft that only its person sees, and it counts after the person saved it."""
from datetime import date, timedelta
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import people
import personal
import veil
from auth import role
from inventory import RELATION_LABELS, relation_key, resolve, retired, snapshot

# These say what happened to a question, not what the answer is.
MOVES = ("draft","paused","passed","reopened","settled")
CLOSED = ("useless","withdrawn")
MOST_PARTS, MOST_ASKED = 30, 10


def refuse(status, text):
    raise HTTPException(status,text)


def plain(text):
    return " ".join(text.split()).casefold()


def settle(r):
    """What is known about each part, from all turns in their order. Fills in parts, state, paused and party."""
    claims, unknown = {ref:{} for ref in r["scope"]}, {ref:set() for ref in r["scope"]}
    r["paused"], r["party"], r["passed"], state = None, None, None, None
    for e in sorted(r["events"]+r["moves"],key=lambda e:e["id"]):
        if e["action"] == "draft":
            continue
        r["paused"] = e["until"] if e["action"] == "paused" else None
        covers = [ref for ref in e["covers"] if ref in claims]
        if e["action"] == "answered":
            for ref in covers:
                # The own earlier words are corrected. Those of others stay beside it.
                claims[ref].pop(e["actor"],None); claims[ref][e["actor"]] = e; unknown[ref].discard(e["actor"])
        elif e["action"] == "unknown":
            for ref in covers:
                claims[ref].pop(e["actor"],None); unknown[ref].add(e["actor"])
        elif e["action"] == "settled":
            for ref in covers:
                claims[ref] = {a:c for a,c in claims[ref].items() if str(c["id"]) == str(e["facts"].get(ref))} or claims[ref]
        elif e["action"] in ("passed","reopened"):
            # Somebody else is asked, or the same person again. What nobody knew is open for them.
            unknown = {ref:set() for ref in unknown}
            if e["action"] == "passed":
                r["party"], r["passed"] = e["party"] and str(e["party"]), e
        state = e["action"] if e["action"] in CLOSED else None
    r["parts"] = {}
    for ref in r["scope"]:
        said = list(claims[ref].values())
        differ = len({plain(c["said"]) for c in said}) > 1
        r["parts"][ref] = dict(status="conflict" if differ else "answered" if said else "unknown" if unknown[ref] else "open",claims=said,unknown=sorted(unknown[ref]))
    found = {p["status"] for p in r["parts"].values()}
    r["state"] = state or ("open" if found & {"open","conflict"} else "unknown" if "unknown" in found else "saved")
    return r


def left(r, state):
    """Parts that still need somebody. What is out of use needs no answer any more."""
    return [ref for ref,p in r["parts"].items() if p["status"] in ("open","conflict") and ref in state["item"] and not retired(state,ref)]


def text_for(r, state):
    """What My tasks asks for: only what is still open."""
    name = lambda refs:", ".join(state["item"][ref]["name"] for ref in refs[:5])+(f" and {len(refs)-5} more" if len(refs) > 5 else "")
    rest = left(r,state)
    differ = [ref for ref in rest if r["parts"][ref]["status"] == "conflict"]
    if differ:
        return r["text"]+" People say different things about "+name(differ)+"."
    return r["text"] if len(rest) == len(r["scope"]) else r["text"]+" Still open: "+name(rest)+"."


def responsible(r, finder):
    """Whom a question goes to: the one it was passed to, otherwise whoever looks after the item."""
    if r["scope"] and r["party"]:
        return r["party"], "It was passed on to you"
    return finder.item(r["item"])


def mine(db, user, rows, finder, entries):
    """Which of these questions this person may answer, and why."""
    from integrations import manager
    from tasks import deliver
    today, found = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"], []
    for r in rows:
        party, why = responsible(r,finder)
        found.append(dict(key="ask:"+str(r["id"]),version="1",item=r["item"],party=party,why=why,since=None))
    deliver(db,user.tenant,found,entries,today)
    me, boss = people.person_of(db,user), manager(user)
    return {t["key"][4:]:t["why"] for t in found if me and str(me["id"]) in t["people"] or t["admins"] and boss}


def draft_of(r, user):
    """What this person, or their assistant, wrote down and did not save yet."""
    writers = (user.subject,personal.actor(user.subject))
    last = next((e for e in reversed(r["moves"]) if e["action"] == "draft" and e["actor"] in writers),None)
    done = max((e["id"] for e in r["events"] if e["actor"] == user.subject),default=0)
    return dict(said=last["said"],covers=[ref for ref in last["covers"] if ref in r["scope"]],where=(last["facts"] or {}).get("where",""),via=last["via"],at=last["recorded_at"]) if last and last["id"] > done and last["said"] else None


def view(r, state, user, you, entries):
    """One question for one person. Drafts of others are not even mentioned."""
    from integrations import manager
    item = lambda ref:state["item"].get(ref)
    named = []
    for a in r["about"]:
        if a["kind"] == "relation" and a["ref"] in state["relation"]:
            e = state["relation"][a["ref"]]
            named.append(f"{state['item'][e['subject']]['name']} {RELATION_LABELS.get(relation_key(e['name']),e['name'])} {state['item'][e['target']]['name']}"+("" if e["active"] else ", which has ended"))
    return dict(question=str(r["id"]),seen=r["seen"],item=r["item"],name=item(r["item"])["name"],text=r["text"],why=r["why"],by=r["asked_by"],since=r["recorded_at"],state=r["state"],
                you=you,decides=manager(user) or bool(you) and not r["party"],connection=named[0] if named else None,
                paused=r["paused"],passed=dict(by=r["passed"]["actor"],note=r["passed"]["said"],to=entries[r["party"]]["name"] if r["party"] in entries else None) if r["passed"] and not offered(r) else None,offered=offered(r),
                draft=draft_of(r,user) if you else None,
                parts=[dict(ref=ref,name=item(ref)["name"] if item(ref) else "Gone",revision=item(ref)["revision"] if item(ref) else 0,
                            status="gone" if not item(ref) or retired(state,ref) else p["status"],unknown_by=p["unknown"],
                            claims=[dict(id=c["id"],said=c["said"],where=(c["facts"] or {}).get("where",""),by=c["actor"],via=c["via"],at=c["recorded_at"],you=c["actor"] == user.subject,
                                         changed=bool(item(ref)) and c["base"].get(ref) != item(ref)["revision"]) for c in p["claims"]]) for ref,p in r["parts"].items()])


def context(db, tenant):
    from questions import finder_for, read
    state = snapshot(db,tenant)
    resolve(state)
    finder, entries = finder_for(db,tenant,state)
    return state, finder, entries, [r for r in read(db,tenant) if r["scope"] and r["item"] in state["item"]]


def listed(db, user):
    """For the page and for the own assistant: what waits for this person, and what became of their own questions."""
    from questions import waiting
    from integrations import manager
    state, finder, entries, rows = context(db,user.tenant)
    wait = waiting(rows,state)
    own = mine(db,user,wait,finder,entries)
    asked = [view(r,state,user,own.get(str(r["id"])),entries) for r in wait if str(r["id"]) in own or manager(user) and not offered(r)]
    sent = [view(r,state,user,own.get(str(r["id"])),entries) for r in reversed(rows) if r["asked_by"] == user.subject and r["state"] != "withdrawn" and not offered(r)][:20]
    return asked, sent


def found(db, user, key):
    """The question with what is needed to act on it. For anyone who may not, it does not exist."""
    from integrations import manager
    state, finder, entries, rows = context(db,user.tenant)
    r = next((r for r in rows if r["id"] == key),None)
    you = mine(db,user,[r],finder,entries).get(str(key)) if r else None
    if not r or not you and not manager(user) and r["asked_by"] != user.subject:
        refuse(404,"There is no such question for you.")
    return r, you, state, entries


def add(db, key, action, actor, said="", covers=(), facts=None, base=None, via="", party=None, until=None, request=None):
    return db.execute("""INSERT INTO question_event(question,action,said,facts,actor,covers,base,via,party,until,request)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",(key,action,said,Jsonb(facts or {}),actor,list(covers),Jsonb(base or {}),via,party,until,request)).fetchone()["id"]


def pick(r, state, covers):
    """The parts a turn is about. Each must be one of this question and still in use."""
    refs = list(dict.fromkeys(covers))
    if not refs or not set(refs) <= set(r["scope"]) or any(ref not in state["item"] or retired(state,ref) for ref in refs):
        refuse(422,"Say for which of the listed things this is true.")
    return refs


def place_of(text):
    """Where it can be looked up: a place in words, or a link. Kept as it was said, and never opened from here."""
    text = " ".join((text or "").split())
    if len(text) > 300 or not text.isprintable():
        refuse(422,"Say in at most 300 characters where it can be looked up.")
    # A link that lets everybody in is a key, and a key does not belong here.
    if "://" in text and (veil.SECRET.search(text) or re.search(r"://[^/\s]*@",text)):
        refuse(422,"This link seems to hold a password or a key. Name the place in words instead.")
    return text


def write_down(connect, user, via, key, seen, said, covers, where=""):
    """An assistant writes down what its person said. Nobody else sees it, and it counts only after the person saved it."""
    from questions import lock
    said = said.strip()
    if not said or len(said) > 2000 or "\0" in said:
        refuse(422,"Write down what the person said, at most 2000 characters.")
    where = place_of(where)
    with connect() as db:
        lock(db,user.tenant)
        r, you, state, _ = found(db,user,key)
        if not you:
            refuse(403,"This question is for somebody else.")
        if r["state"] in CLOSED or r["seen"] != seen:
            refuse(409,"This question changed. Read it again with my_questions.")
        refs = pick(r,state,covers)
        before = draft_of(r,user)
        if not before or (before["said"],before["covers"],before["where"]) != (said,refs,where):
            add(db,key,"draft",personal.actor(user.subject),said,refs,facts=dict(where=where) if where else None,via=via)
    return dict(status="draft",question=str(key),note="Written down, not saved. Your person confirms it on the page, under My tasks.")


def put_aside(connect, user, via, key, seen, until):
    """Not now. No record changes, and the person sees it on the page and can take it up again there."""
    from questions import lock
    with connect() as db:
        lock(db,user.tenant)
        r, you, _, _ = found(db,user,key)
        if not you:
            refuse(403,"This question is for somebody else.")
        if r["state"] in CLOSED or r["seen"] != seen:
            refuse(409,"This question changed. Read it again with my_questions.")
        today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
        if not today < until <= today+timedelta(days=366):
            refuse(422,"Choose a date within the next year.")
        if r["paused"] != until:
            add(db,key,"paused",personal.actor(user.subject),via=via,until=until)
    return dict(status="put aside",question=str(key),until=until.isoformat(),note="It comes back on that day. Your person finds it under My tasks, Put aside.")


OFFERED = "What should be known about this?"


def offer(connect, user, via, item, said, covers, where=""):
    """Something nobody asked for. It waits as a draft in the tasks of the person, and only they can save it."""
    from questions import lock, waiting
    said = said.strip()
    if not said or len(said) > 2000 or "\0" in said:
        refuse(422,"Write down what the person said, at most 2000 characters.")
    where = place_of(where)
    with connect() as db:
        lock(db,user.tenant)
        state, _, _, rows = context(db,user.tenant)
        if item not in state["item"]:
            refuse(404,"No CI has this ID. Use search to find it.")
        scope, me = scope_of(state,item,covers), people.person_of(db,user)
        if not me:
            refuse(403,"The sign-in of your person is not connected to a user record yet. An administrator does this on the People page.")
        own = [r for r in waiting(rows,state) if r["asked_by"] == user.subject and offered(r)]
        # The same words twice, for example after a lost answer, are one thing.
        again = next((r for r in own if r["item"] == item and r["scope"] == scope and (draft_of(r,user) or {}).get("said") == said),None)
        if again:
            return dict(status="draft",question=str(again["id"]),note="This waits already under My tasks.")
        if len(own) >= MOST_ASKED:
            refuse(429,f"{MOST_ASKED} things your person said wait already. They have to save or drop some on the page first.")
        key, at = uuid4(), state["item"][item]["revision"]
        db.execute("INSERT INTO question(id,tenant,item,item_revision,keys,text,why,asked_by,about,scope) VALUES (%s,%s,%s,%s,'{}',%s,%s,%s,%s,%s)",
                   (key,user.tenant,item,at,OFFERED,"You told it to your assistant. Is it right, and for all of these?",user.subject,Jsonb([dict(kind="item",ref=item,revision=at),dict(kind="offer",ref=item,revision=at)]),scope))
        add(db,key,"passed",user.subject,party=me["id"])
        add(db,key,"draft",personal.actor(user.subject),said,scope,facts=dict(where=where) if where else None,via=via)
    return dict(status="draft",question=str(key),note="Written down, not saved. Your person confirms it on the page, under My tasks.")


def offered(r):
    return any(a["kind"] == "offer" for a in r["about"])


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    item: str = Field(max_length=64)
    text: str = Field(min_length=3,max_length=300,pattern=r"^[^\x00]*$")
    why: str = Field(min_length=1,max_length=300,pattern=r"^[^\x00]*$")
    # A connection of the item, if the question is about that.
    relation: str = Field(default="",max_length=64)
    parts: list[str] = Field(default_factory=list,max_length=MOST_PARTS)
    party: UUID | None = None
    request: UUID


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seen: int = Field(ge=0)
    request: UUID
    action: Literal["answer","unknown","later","pass","reopen","settle","useless","withdraw"]
    said: str = Field(default="",max_length=2000,pattern=r"^[^\x00]*$")
    covers: list[str] = Field(default_factory=list,max_length=MOST_PARTS)
    # The revisions that were on the screen.
    base: dict[str,int] = Field(default_factory=dict,max_length=MOST_PARTS)
    until: date | None = None
    party: UUID | None = None
    # Where it can be looked up, for an answer.
    where: str = Field(default="",max_length=400)
    # For different statements: which one counts, by part.
    keep: dict[str,int] = Field(default_factory=dict,max_length=MOST_PARTS)


def scope_of(state, item, parts):
    refs = list(dict.fromkeys(parts)) or [item]
    if any(ref not in state["item"] or retired(state,ref) for ref in [item,*refs]):
        refuse(422,"Choose CIs that are in use.")
    return refs


def register_interview(app, identity, connect):
    from integrations import manager
    from questions import lock, waiting

    def writer(user=Depends(identity)):
        if role(user) in ("reader","guest"):
            refuse(403,"Reviewer role required")
        return user

    def can_answer(db, tenant, entries, party):
        from handover import able
        from tasks import members
        if not members(entries,party) & able(db,tenant):
            refuse(422,"Choose somebody who can sign in here and save an answer.")

    @app.get("/interview.js")
    def script(user=Depends(identity)):
        return FileResponse("interview.js",media_type="text/javascript")

    @app.post("/interview")
    def ask(a:Ask,user=Depends(writer)):
        """A person asks somebody. The question goes to whoever looks after the item, or to the person that is named."""
        if not a.text.endswith("?"):
            refuse(422,"Write one question with a question mark.")
        with connect() as db:
            lock(db,user.tenant)
            state, finder, entries, rows = context(db,user.tenant)
            again = db.execute("SELECT question FROM question_event e JOIN question q ON q.id=e.question WHERE q.tenant=%s AND e.request=%s AND e.actor=%s",
                               (user.tenant,a.request,user.subject)).fetchone()
            if again:
                return dict(question=str(again["question"]))
            scope, about = scope_of(state,a.item,a.parts), [dict(kind="item",ref=a.item,revision=state["item"][a.item]["revision"])]
            if a.relation:
                edge = state["relation"].get(a.relation)
                if not edge or not edge["active"] or a.item not in (edge["subject"],edge["target"]):
                    refuse(422,"Choose a current connection of this CI.")
                about.append(dict(kind="relation",ref=a.relation,revision=edge["revision"]))
            mine_open = [r for r in waiting(rows,state) if r["asked_by"] == user.subject]
            if any(r["item"] == a.item and plain(r["text"]) == plain(a.text) for r in waiting(rows,state)):
                refuse(409,"This was asked already and is still open.")
            if len(mine_open) >= MOST_ASKED:
                refuse(429,f"{MOST_ASKED} of your questions wait already. Wait for an answer, or take one back.")
            if a.party:
                can_answer(db,user.tenant,entries,str(a.party))
            key = uuid4()
            db.execute("INSERT INTO question(id,tenant,item,item_revision,keys,text,why,asked_by,about,scope) VALUES (%s,%s,%s,%s,'{}',%s,%s,%s,%s,%s)",
                       (key,user.tenant,a.item,state["item"][a.item]["revision"]," ".join(a.text.split())," ".join(a.why.split()),user.subject,Jsonb(about),scope))
            # The first event keeps the request, so that the same one twice asks once.
            add(db,key,"passed" if a.party else "reopened",user.subject,party=a.party,request=a.request)
        return dict(question=str(key))

    @app.post("/interview/{question}")
    def turn(question:UUID,t:Turn,user=Depends(writer)):
        """One turn. It changes no record, and it says what is still open."""
        with connect() as db:
            lock(db,user.tenant)
            # The answer to the first try got lost on the way. It counted, also if the question went to somebody else since.
            if db.execute("SELECT 1 FROM question_event e JOIN question q ON q.id=e.question WHERE q.tenant=%s AND q.id=%s AND e.request=%s AND e.actor=%s",
                          (user.tenant,question,t.request,user.subject)).fetchone():
                return dict(question=str(question),state="saved")
            r, you, state, entries = found(db,user,question)
            if r["seen"] != t.seen:
                refuse(409,"Somebody added something meanwhile. Your text is still here. Look at it, then save again.")
            asker = r["asked_by"] == user.subject
            if t.action == "withdraw":
                if not asker and not manager(user) or r["state"] in CLOSED:
                    refuse(403,"Only who asked can take it back.")
                add(db,question,"withdrawn",user.subject,request=t.request)
            elif r["state"] in CLOSED:
                refuse(409,"This question is closed.")
            elif t.action == "reopen":
                # Also for the one who asked: what nobody knew can be asked again.
                if r["state"] != "unknown":
                    refuse(409,"Nothing here is noted as not known.")
                add(db,question,"reopened",user.subject,request=t.request)
            elif not you and not manager(user):
                refuse(403,"This question is for somebody else.")
            elif t.action == "later":
                today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
                if not t.until or not today < t.until <= today+timedelta(days=366):
                    refuse(422,"Choose a date within the next year.")
                if t.said.strip():
                    add(db,question,"draft",user.subject,t.said.strip(),[ref for ref in t.covers if ref in r["scope"]])
                add(db,question,"paused",user.subject,until=t.until,request=t.request)
            elif t.action == "pass":
                if not t.party and not r["party"]:
                    refuse(422,"Choose who might know it.")
                if t.party:
                    can_answer(db,user.tenant,entries,str(t.party))
                # The note is for the next person. Nothing that was only written down goes with it.
                add(db,question,"passed",user.subject,t.said.strip()[:500],party=t.party,request=t.request)
            elif t.action == "useless":
                add(db,question,"useless",user.subject,request=t.request)
            else:
                refs = pick(r,state,t.keep if t.action == "settle" else t.covers)
                now = {ref:state["item"][ref]["revision"] for ref in refs}
                if any(t.base.get(ref) != at for ref,at in now.items()):
                    refuse(409,"The record changed after this was shown. Look at it again, then answer.")
                if t.action == "settle":
                    if not manager(user) and (r["party"] or not you):
                        refuse(403,"Whoever looks after it decides which one counts.")
                    if any(r["parts"][ref]["status"] != "conflict" or t.keep[ref] not in {c["id"] for c in r["parts"][ref]["claims"]} for ref in refs):
                        refuse(422,"Choose one of the statements.")
                    add(db,question,"settled",user.subject,covers=refs,facts={ref:str(t.keep[ref]) for ref in refs},base=now,request=t.request)
                elif t.action == "unknown":
                    add(db,question,"unknown",user.subject,covers=refs,base=now,request=t.request)
                else:
                    said, draft = t.said.strip(), draft_of(r,user)
                    if not said:
                        refuse(422,"Write an answer, or choose “I don't know”.")
                    add(db,question,"answered",user.subject,said,refs,facts=dict(where=place) if (place := place_of(t.where)) else None,base=now,request=t.request,via=draft["via"] if draft and draft["said"] == said else "")
            if t.action in ("pass","withdraw"):
                return dict(question=str(question),state=t.action)
            r, you, state, entries = found(db,user,question)
            return view(r,state,user,you,entries)
