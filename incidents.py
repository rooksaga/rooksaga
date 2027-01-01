"""What does not work, who has it now, what was tried and what helped.

A record is one report and steps that are only added. There is no status that somebody keeps up to date: who has it now
follows from the steps. Everything else is worked out when somebody looks: the priority from the service, who repairs from
the same rules as everywhere (core/duties.py, core/assign.py), and the ways to repair from articles, assets and contracts.

An assistant reports, asks, tries and suggests. The service, the cause and the end are always said by a person."""
from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from core import clock, people
from core.duties import finder_of
from core.rights import manager, role
from core.responsible import members
from core.impact import impact
from core.inventory import parents, resolve, retired, snapshot

log = logging.getLogger("rooksaga.incidents")
FAR, PER_DAY = timedelta(days=366), 30
# An agent for first help that does nothing must not hold anybody up. A person who does not answer neither.
AGENT, SILENT, SHOWN = timedelta(minutes=15), timedelta(days=7), timedelta(days=30)
# How soon it hurts, to the priority if the service is down and if it still works in part.
PRIORITY = {"hour":("High","Normal"),"day":("Normal","Low"),"week":("Low","Low"),"longer":("Low","Low")}
ORDER = ("High","Normal","Low")
# Who may add which step. The one who repairs may do what first help may.
REPORTER = {"answered","confirmed","still","note"}
HELPER = {"service","cause","took","handed","said","asked","tried","reported","returned","works","repaired","priority","extent","note","closed","merged"}
ASSISTANT = {"said","asked","tried","handed","note","maybe","answered","still"}
BARE = {"took","confirmed","works","repaired","cause","service","tried","extent","merged","maybe","reported","still","returned"}


def refuse(status, text):
    raise HTTPException(status,text)


def read(db, tenant, key=None, back=None):
    rows = db.execute("SELECT * FROM incident WHERE tenant=%s"+(" AND id=%s" if key else "")+" ORDER BY recorded_at DESC,id",(tenant,*([key] if key else []))).fetchall()
    steps = {}
    for s in db.execute("SELECT s.* FROM incident_step s JOIN incident i ON i.id=s.incident WHERE i.tenant=%s"+(" AND i.id=%s" if key else "")+" ORDER BY s.id",(tenant,*([key] if key else []))).fetchall():
        steps.setdefault(s["incident"],[]).append(s)
    return [dict(r,steps=steps.get(r["id"],[]),**stand(r,steps.get(r["id"],[]))) for r in rows]


def stand(row, steps):
    """Where it stands, from the steps alone."""
    now = dict(service_is=row["service"] if row["sure"] else "",guess="" if row["sure"] else row["service"],cause="",maybe="",handed="",taken="",asked="",works=False,detour=False,
               repaired=False,confirmed=False,provider="",wanted=None,partly=False,closed="",into="",reporters=[row["reporter"]],helped=False,turn=row["recorded_at"],seen=None,last=0,moved=row["recorded_at"])
    for s in steps:
        kind, said, more = s["kind"], s["said"], s["more"]
        now["last"], now["moved"] = s["id"], s["recorded_at"]
        if kind == "joined":
            now["reporters"].append(s["actor"])
        elif kind == "seen":
            now["seen"] = dict(more,at=s["recorded_at"])
        elif kind == "service":
            now.update(service_is=more["item"],guess="")
        elif kind == "cause":
            now.update(cause=more["item"],maybe="")
        elif kind == "maybe":
            now["maybe"] = more["item"]
        elif kind in ("handed","took"):
            now["handed"] = now["handed"] or said or "Somebody took it"
            now["taken"] = s["actor"] if kind == "took" else ""
        elif kind == "asked":
            now["asked"] = said
        elif kind == "answered":
            now["asked"] = ""
        elif kind == "reported":
            now["provider"] = more["name"]
        elif kind == "returned":
            now["provider"] = ""
        elif kind in ("works","repaired"):
            # Who reported it is asked again only if it did not work before.
            now.update(confirmed=now["works"] and now["confirmed"] or s["actor"] in now["reporters"],works=True,detour=kind == "works",repaired=kind == "repaired",provider="" if kind == "repaired" else now["provider"])
        elif kind == "confirmed":
            now.update(confirmed=True,detour=now["detour"] or not now["works"],works=True,asked="")
        elif kind == "still":
            now.update(works=False,detour=False,repaired=False,confirmed=False,asked="")
        elif kind == "priority":
            now["wanted"] = dict(value=more["value"],why=said,by=s["actor"])
        elif kind == "extent":
            now["partly"] = more["partly"]
        elif kind == "closed":
            now["closed"] = said
        elif kind == "merged":
            now.update(closed="It belongs to another incident.",into=more["into"])
        if s["actor"].startswith("agent:"):
            now.update(helped=True,turn=s["recorded_at"])
        elif kind in ("answered","still"):
            now["turn"] = s["recorded_at"]
        if now["repaired"] and now["confirmed"]:
            now["closed"] = now["closed"] or "It is repaired, and it works again."
    return now


def about(r):
    """The CI that says who repairs it: the cause, or else the service."""
    return r["cause"] or r["service_is"] or r["guess"]


class Desk:
    """Everything that is worked out about records, for one state of the inventory."""
    def __init__(self, db, tenant, user=None, agent="", finder=None):
        import questions
        from core.callers import active_agents
        self.db, self.tenant, self.finder = db, tenant, finder or finder_of(db,tenant)
        self.user, self.agent, self.known = user, agent, {}
        self.state, self.entries, self.agents = self.finder.state, self.finder.entries, active_agents(db,tenant)
        self.one = self.finder.rules.first(self.agents) and self.finder.rules.one
        self.soon = {item:v["value"] for (item,key),v in questions.told(questions.read(db,tenant)).items() if key == "missing" and v["value"] in PRIORITY}
        self.links = people.links(db,tenant)
        self.now = db.execute("SELECT now() AS t").fetchone()["t"]

    def named(self, key):
        return self.state["item"][key]["name"] if key in self.state["item"] else ""

    def item(self, key):
        return dict(id=key,name=self.named(key)) if key in self.state["item"] else None

    def is_service(self, key):
        return key in self.state["item"] and "Business service" in parents(self.state["class"],self.state["item"][key]["category"])

    def restartable(self, key):
        return key in self.state["item"] and bool({"Compute","Software","Network"} & set(parents(self.state["class"],self.state["item"][key]["category"])))

    def person(self, account):
        row = self.links.get(account)
        return str(row["person"]) if row and row["state"] == "linked" else None

    def first(self):
        return self.finder.rules.first(self.agents)

    def repairs(self, r):
        """Who has level 2, and why. Without a service or somebody for it that is the last line of the rules."""
        key = about(r)
        if key not in self.known:
            party, why = self.finder.duty("support",key) if key in self.state["item"] else (None,"Nobody knows yet which service it is")
            rest = self.finder.rules.lines[-1]
            if not party and self.finder.rules.has(rest):
                party, why = rest["party"], why+". "+self.finder.name(rest["party"])+" gets everything else"
            self.known[key] = party, why
        return self.known[key]

    def level(self, r):
        """1 while first help has it. An agent that says nothing for a while is passed over, so nobody waits for it."""
        if not self.one or r["handed"] or r["works"]:
            return 2
        return 2 if self.one["kind"] == "agent" and (r["cause"] or self.now-r["turn"] > AGENT) else 1

    def has(self, r):
        """Who has it now. That is the status."""
        first, (party, why) = self.first(), self.repairs(r)
        second = self.finder.name(party) if party else "The administrators"
        if r["closed"]:
            return dict(level=0,name="",says="Closed",waits="")
        if r["asked"]:
            return dict(level=0,name="",says="Waits for an answer",waits="reporter")
        if r["works"] and not r["confirmed"]:
            return dict(level=0,name="",says="Waits to hear whether it works again",waits="reporter")
        if r["provider"]:
            return dict(level=3,name=r["provider"],says="Has it now. "+second+" keeps it",waits="")
        if self.level(r) == 1:
            return dict(level=1,name=first["name"],says="Has it now",waits="")
        return dict(level=2,name=second,says="It works again. The repair is still open" if r["works"] else "Has it now",waits="")

    def helps(self, r):
        """Whether this person gives first help or repairs it. Whoever keeps the records may do both. An agent only gives first help."""
        if self.agent or not self.user:
            return bool(self.agent and self.one and self.one["kind"] == "agent" and self.one["id"] == self.agent and not r["closed"])
        user, me = self.user, people.person_of(self.db,self.user)
        parties = [self.one["id"]] if self.one and self.one["kind"] == "party" else []
        return manager(user) or bool(me) and any(str(me["id"]) in members(self.entries,p) for p in [*parties,self.repairs(r)[0]] if p)

    def sees(self, r):
        """Whether this person may read the record: the team, whoever reported it, and whoever helps."""
        return bool(self.user) and (role(self.user) in ("administrator","editor","reviewer") or self.user.subject in r["reporters"]) or self.helps(r)

    def priority(self, r):
        """Worked out, never asked for. The service that hurts soonest counts, also one that the cause stops as well."""
        from questions import SET
        # The question is asked for technical services too, so their answer counts as well.
        hit = [k for k in [r["cause"],*(a["item"] for a in impact(self.state,r["cause"])["affected"])] if self.is_service(k) or k in self.soon] if r["cause"] in self.state["item"] else []
        services = list(dict.fromkeys([k for k in (r["service_is"] or r["guess"],) if k in self.state["item"]]+hit))
        key = min(services,key=lambda k:(list(PRIORITY).index(self.soon.get(k,"day")),k not in self.soon),default=None)
        value = PRIORITY[self.soon.get(key,"day")][r["partly"]]
        why = ("Nobody knows yet which service it is, so a day is assumed." if not key else
               f"{self.named(key)} can be missing for {'longer than a week' if self.soon[key] == 'longer' else SET['missing']['choices'][self.soon[key]].lower()}." if key in self.soon else
               f"Nobody said how long {self.named(key)} can be missing, so a day is assumed.")+(" It still works in part." if r["partly"] else "")
        if r["works"] and not r["closed"]:
            value, why = ORDER[min(ORDER.index(value)+1,2)], why+" It works again, so it can wait longer."
        if r["wanted"]:
            return dict(value=r["wanted"]["value"],why=r["wanted"]["why"],by=r["wanted"]["by"],would_be=value)
        return dict(value=value,why=why,by=None,would_be=value)

    def needed(self, r):
        """What the cause can be: everything that the service needs, and the service itself."""
        from core import hours
        key = r["service_is"] or r["guess"]
        return [k for k in hours.reached(self.state,key) if not retired(self.state,k)] if key in self.state["item"] else []

    def likely(self, r):
        """What was silent at the start, without what stood still because of it. Then what ran with something critical on it, because that can be behind it as well."""
        from core.impact import reasons, ways
        way, rows = ways(self.state), [x for x in (r["seen"] or {}).get("rows",()) if not x["planned"] and x["item"] in self.state["item"]]
        first = lambda keys:[k for k in dict.fromkeys(keys) if not reasons(self.state,way,k,keys)]
        return list(dict.fromkeys(first([x["item"] for x in rows if x["state"] in ("problem","off")])+first([x["item"] for x in rows if x.get("severe")])))

    def ways(self, r):
        """What can make it work again, the quickest first. Each names its source, and without a source there is none."""
        import owned
        from agent_read import documents
        from core.reading import visible
        key = r["cause"] or (self.likely(r) or [r["service_is"] or r["guess"]])[0]
        if key not in self.state["item"]:
            return []
        me, boss, today = (people.person_of(self.db,self.user),manager(self.user),self.now.date()) if self.user else (None,False,self.now.date())
        tried, open_ = {s["more"].get("way"):s["more"].get("helped") for s in r["steps"] if s["kind"] == "tried"}, visible(self.db,self.tenant,None)
        asked = dict.fromkeys([key,r["service_is"] or r["guess"]])
        found = []
        for k in [k for k in asked if k in self.state["item"]]:
            for d in documents(self.db,self.tenant,self.state,k):
                if d["id"] in open_ and open_[d["id"]]["type"] != "rules" and not d["expired"] and (d["about"] == "this CI" or k == key) and all(w["ref"] != d["id"] for w in found):
                    found.append(dict(kind="article",ref=d["id"],name=d["title"],says="Follow the article",note="" if d["about"] == "this CI" else "It is about this kind of CI, not only about this one."))
        have = owned.for_item(self.db,self.tenant,self.state,key,boss,str(me["id"]) if me else None)
        # Serial numbers, dates and what lies in stock are for those who keep the assets.
        everything = owned.records(self.db,self.tenant) if boss else {}
        for d in have["devices"]:
            mine = everything.get(d["record"])
            for ref,a in everything.items():
                if mine and a["type"] == "asset" and a["state"] == "in stock" and a["kind"] == mine["kind"] and (a["maker"],a["called"]) == (mine["maker"],mine["called"]) and mine["called"]:
                    found.append(dict(kind="asset",ref=ref,name=a["name"],says="Use the spare one",note="The same model. It is in stock."))
        for c in have["contracts"]:
            if c["helps"] and not c["over"]:
                found.append(dict(kind="contract",ref=c["record"],name=c["name"],says="Report it to "+(c["provider"] or c["name"]),provider=c["provider"] or c["name"],note="Only they can repair what belongs to them."))
        for d in have["devices"]:
            until = owned.day(mine["warranty_until"]) if (mine := everything.get(d["record"])) and mine["warranty_until"] else None
            if until and until >= today:
                found.append(dict(kind="asset",ref=d["record"],name=d["name"],says="Use the warranty",note=f"It ends on {until.isoformat()}. It can take days."))
        return [dict(w,key=(k := w["kind"]+":"+w["ref"]+(":warranty" if "warranty" in w["says"] else "")),tried=k in tried,helped=bool(tried.get(k))) for w in found]

    def same(self, rows, r=None, service=""):
        """Open records that this one could belong to: the same cause, or one that is about this service."""
        found = []
        for o in rows:
            if o["closed"] or r and o["id"] == r["id"]:
                continue
            hit = [o["service_is"] or o["guess"]]+([a["item"] for a in impact(self.state,o["cause"])["affected"]] if o["cause"] in self.state["item"] else [])
            if r and r["cause"] and r["cause"] == o["cause"] or service and service in hit:
                found.append(o)
        return found


def told(desk, r, rows=(), full=False):
    """One record for the page and for assistants."""
    has, name = desk.has(r), r["service_is"] or r["guess"]
    first, (party, why) = desk.first(), desk.repairs(r)
    helper = desk.helps(r)
    contact = first["name"] if first and (not first["agent"] or desk.level(r) == 1 or r["helped"]) else desk.finder.name(party) if party else "The administrators"
    result = dict(id=str(r["id"]),said=r["said"],since=r["since"],recorded_at=r["recorded_at"],reporter=r["reporter"],you=bool(desk.user) and desk.user.subject in r["reporters"],reports=len(set(r["reporters"])),
                  service=desk.item(name),sure=bool(r["service_is"]) or not name,cause=desk.item(r["cause"]),has=has,priority=desk.priority(r),closed=r["closed"],into=r["into"],helper=helper,
                  step=r["last"],moved=r["moved"],works=r["works"],detour=r["detour"],contact=contact)
    if not full:
        return result
    ways = desk.ways(r) if helper else []
    third = [w["provider"] for w in ways if w["kind"] == "contract"]
    levels = [dict(level=1,name=first["name"] if first else "",does="First help"),dict(level=2,name=desk.finder.name(party) if party else "The administrators",does="Repairs it",why=why),
              dict(level=3,name=r["provider"] or ", ".join(dict.fromkeys(third)),does="Provider")]
    from entitled import Who
    seen = r["seen"] and dict(r["seen"],rows=[x for x in r["seen"]["rows"] if x["item"] in desk.state["item"]])
    return result | dict(levels=levels,asked=r["asked"],partly=r["partly"],repaired=r["repaired"],confirmed=r["confirmed"],handed=r["handed"],seen=seen,maybe=desk.item(r["maybe"]),
        likely=[desk.item(k) for k in desk.likely(r)] if helper else [],ways=ways,restart=desk.restartable(r["cause"]),provider=r["provider"],choices=[desk.item(k) for k in desk.needed(r)] if helper else [],
        may_use=Who(desk.db,desk.tenant,desk.state).stops(name,r["cause"]) if helper else None,
        same=[dict(id=str(o["id"]),said=o["said"],since=o["since"]) for o in desk.same(rows,r) if desk.sees(o)] if helper else [],
        steps=[dict(id=s["id"],kind=s["kind"],said=s["said"],by=s["actor"],agent=desk.agents.get(s["actor"][6:],{}).get("name","An agent") if s["actor"].startswith("agent:") else "",via=s["via"],at=s["recorded_at"],name=desk.named(s["more"].get("item","")) or s["more"].get("name",""),helped=s["more"].get("helped"),value=s["more"].get("value"),partly=s["more"].get("partly"),record=s["more"].get("record"))
               for s in r["steps"] if s["kind"] != "seen"])


def add(db, key, kind, actor, said="", via="", **more):
    db.execute("INSERT INTO incident_step(incident,kind,said,more,actor,via) VALUES (%s,%s,%s,%s,%s,%s)",(key,kind,said.strip(),Jsonb(more),actor,via))


def lock(db, tenant):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('incidents'))",(tenant,))


def look(connect, tenant, key, service):
    """What the tools say at the start and what was changed in the last seven days. Kept once, as evidence of that moment."""
    from core import dots, live
    from agent_read import changed
    from core.hours import reached
    seen = dict(rows=[],changed=[],asked=[],failed=[])
    try:
        with connect() as db:
            state = snapshot(db,tenant)
            if service in state["item"]:
                resolve(state)
                asked, facts = live.sources(db,tenant,state,service), dots.stored(db,tenant)
                week = datetime.now(timezone.utc)-timedelta(days=7)
                seen["changed"] = [dict(item=c["id"],name=c["name"],on=c["on"].isoformat(),what=c["what"]) for c in changed(db,tenant,state,reached(state,service)) if c["on"] > week]
            else:
                asked = []
        # No transaction is open while a tool is asked.
        for t in live.ask_all(tenant,state,service,asked,dots.more(facts)) if asked else []:
            seen["failed" if t["error"] else "asked"].append(t["title"])
            for n in t["around"]:
                if n["needed"] and n["state"] not in ("noted","unknown"):
                    seen["rows"].append(dict(item=n["item"],name=n["name"],state=n["state"],says=n["says"],since=n["since"],tool=t["title"],planned=bool(n.get("planned")),severe=bool(n.get("severe"))))
    except Exception as exc:
        # Only the type. A message can repeat an address or an answer. The report itself is safe.
        log.error("The start of an incident was not looked at: %s",type(exc).__name__)
        seen["failed"].append("Rooksaga")
    with connect() as db:
        add(db,key,"seen","rooksaga",**seen)


def report(connect, user, n, via=""):
    """A new record, or one more report for one that is open."""
    if role(user) not in ("administrator","editor","reviewer","reader"):
        refuse(403,"Sign in with a role to report an incident.")
    now = datetime.now(timezone.utc)
    since = n.since or now
    if not n.said.strip():
        refuse(422,"Say in one sentence what does not work.")
    if not now-FAR < since <= now+timedelta(minutes=5):
        refuse(422,"Choose a time that is not in the future.")
    with connect() as db:
        lock(db,user.tenant)
        if db.execute("SELECT count(*) AS n FROM incident WHERE tenant=%s AND reporter=%s AND recorded_at>now()-interval '1 day'",(user.tenant,user.subject)).fetchone()["n"] >= PER_DAY:
            refuse(429,"That is a lot for one day. Please talk to somebody.")
        desk = Desk(db,user.tenant,user)
        if n.service and not (desk.is_service(n.service) and not retired(desk.state,n.service)):
            refuse(422,"Choose a business service, or say that you do not know it.")
        if n.same:
            row = next(iter(read(db,user.tenant,n.same)),None)
            if not row or row["closed"] or row not in desk.same([row],service=n.service) and not desk.sees(row):
                refuse(409,"That incident is closed or about something else. Report it as a new one.")
            add(db,row["id"],"joined",user.subject,n.said,via,since=since.isoformat())
            return dict(id=str(row["id"]),joined=True)
        key = uuid4()
        db.execute("INSERT INTO incident(id,tenant,said,service,sure,since,reporter,via) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                   (key,user.tenant,n.said.strip(),n.service,not via or not n.service,since,user.subject,via))
    # Nobody waits for slow tools. The page shows what they said as soon as it is there.
    threading.Thread(target=look,args=(connect,user.tenant,key,n.service),daemon=True,name="incident").start()
    return dict(id=str(key),joined=False)


def step(connect, tenant, user, key, s, via="", agent=""):
    """One step. The rules are the same on the page and through an assistant, only that an assistant may do less."""
    with connect() as db:
        lock(db,tenant)
        desk, r = Desk(db,tenant,user,agent), next(iter(read(db,tenant,key)),None)
        if not r or not desk.sees(r):
            refuse(404,"Unknown incident, or not yours to read.")
        helper = desk.helps(r)
        # What the tools said at the start may arrive while somebody writes. It changes nothing.
        if s.seen > r["last"] or any(x["id"] > s.seen and x["kind"] != "seen" for x in r["steps"]):
            refuse(409,"Something happened meanwhile. The page shows the current state.")
        may = (HELPER | {"maybe"} if helper else set()) | (REPORTER if user and user.subject in r["reporters"] else set())
        if s.kind not in may or (via or agent) and s.kind not in ASSISTANT:
            refuse(403,"A person decides this on the page." if (via or agent) and s.kind in HELPER | REPORTER else "Only who helps with this incident can do that.")
        if r["closed"] and s.kind != "note":
            refuse(409,"This incident is closed. You can only add a note with a reason.")
        if s.kind not in BARE and not s.said.strip():
            refuse(422,"Write a sentence.")
        actor, more = "agent:"+agent if agent else user.subject, {}
        if s.kind in ("service","cause","maybe"):
            if s.item not in desk.state["item"] or retired(desk.state,s.item) or s.kind == "service" and not desk.is_service(s.item):
                refuse(422,"Choose a business service." if s.kind == "service" else "Choose a CI or a technical service that is in use.")
            more = dict(item=s.item)
        elif s.kind == "handed" and desk.level(r) != 1:
            refuse(409,"First help handed it over already.")
        elif s.kind == "answered" and not r["asked"]:
            refuse(409,"Nobody asked a question.")
        elif s.kind == "returned" and not r["provider"]:
            refuse(409,"It is not at a provider.")
        elif s.kind == "priority":
            if s.value not in ORDER:
                refuse(422,"Choose high, normal or low.")
            more = dict(value=s.value)
        elif s.kind == "extent":
            more = dict(partly=s.partly)
        elif s.kind == "merged":
            other = next(iter(read(db,tenant,s.into)),None) if s.into else None
            if not other or other["closed"] or other["id"] == r["id"]:
                refuse(422,"Choose another incident that is open.")
            for account in dict.fromkeys(r["reporters"]):
                add(db,other["id"],"joined",account,r["said"],since=r["since"].isoformat(),record=str(r["id"]))
            more = dict(into=str(other["id"]))
        elif s.kind in ("tried","reported"):
            way = next((w for w in desk.ways(r) if w["key"] == s.way),None) if s.way else None
            if s.way and not way or not s.way and not s.said.strip() or s.kind == "reported" and not (way and way["kind"] == "contract"):
                refuse(422,"Choose one of the ways, or say in a sentence what was tried.")
            more = dict(name=way["provider"] if s.kind == "reported" else way["says"]+": "+way["name"],way=way["key"]) if way else {}
            if s.kind == "tried":
                more["helped"] = s.helped
        elif s.kind in ("works","repaired") and r["repaired"]:
            refuse(409,"It is repaired already.")
        add(db,r["id"],s.kind,actor,s.said,via,**more)
        # What helped makes it work again. Whether it is repaired as well is the one question that is left.
        if s.kind == "tried" and s.helped and not (via or agent):
            add(db,r["id"],"repaired" if s.repaired else "works",actor)
        return dict(saved=True)


def waiting(db, tenant, state):
    """Open records as tasks: for who has it now, and for who has to answer."""
    rows = [r for r in read(db,tenant) if not r["closed"]]
    if not rows:
        return
    # Working out who repairs what costs time, so only with an open record.
    desk = Desk(db,tenant,finder=finder_of(db,tenant,state))
    for r in rows:
        has, key, title = desk.has(r), "incident:"+str(r["id"]), r["said"].split("\n")[0][:120]
        party, why = desk.repairs(r)
        rank, item = desk.priority(r)["value"], about(r) if about(r) in desk.state["item"] else None
        def one(more, ask, party, why):
            return dict(key=key+more,version=r["last"],title=title,ask=ask,since=clock.day_of(r["recorded_at"]),party=party,why=why,item=item,priority=rank,
                        more=dict(record=str(r["id"])))
        silent = desk.now-r["moved"] > SILENT
        if has["waits"]:
            for account in dict.fromkeys(r["reporters"]):
                if person := desk.person(account):
                    yield one(":"+person,"A question for you: "+r["asked"] if r["asked"] else "Does it work again?",person,"you reported it")
            if not r["repaired"] or silent:
                yield one("","Nobody has answered for a week. Close it with a reason, or ask again." if silent else "It works again. The repair is still open." if r["works"] else "You wait for an answer.",party,why)
        elif has["level"] == 1:
            # An agent has no task list. It gets the record through its own access.
            if desk.one["kind"] == "party":
                yield one("","Look what is broken, help, or hand it over.",desk.one["id"],desk.finder.name(desk.one["id"])+" gives first help")
        else:
            yield one("",f"Waits for {r['provider']}." if r["provider"] else "It works again. The repair is still open." if r["works"] else "It does not work. Find out why, and get it working again.",party,why)


class New(BaseModel):
    model_config = ConfigDict(extra="forbid")
    said: str = Field(min_length=1,max_length=1000,pattern=r"^[^\x00]*$")
    # Empty: the person does not know it.
    service: str = Field(default="",max_length=100)
    # Empty: just now.
    since: AwareDatetime | None = None
    # An open incident that this belongs to.
    same: UUID | None = None


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seen: int = Field(ge=0)
    kind: Literal["service","cause","maybe","took","handed","said","asked","answered","tried","reported","returned","works","repaired","confirmed","still","priority","extent","note","closed","merged"]
    said: str = Field(default="",max_length=1000,pattern=r"^[^\x00]*$")
    item: str = Field(default="",max_length=100)
    way: str = Field(default="",max_length=200)
    helped: bool = False
    repaired: bool = False
    partly: bool = False
    value: str = Field(default="",max_length=20)
    into: UUID | None = None


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    said: str = Field(default="",max_length=1000)
    service: str = Field(default="",max_length=100)


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid")
    said: str = Field(min_length=1,max_length=1000,pattern=r"^[^\x00]*$")


def suggested(desk, said):
    """The business service that the sentence is about. A word of its own name counts before its purpose and what it needs.
    None if nothing fits, or if two names fit equally well: then a person chooses."""
    from core import hours
    from core.reading import EMPTY, close, search, words
    if not said.strip():
        return None
    rows = {k:dict(title=i["name"],markdown=" ".join([i["reason"],*(f"\n# {desk.named(n)}\n" for n in hours.reached(desk.state,k)[1:])])) for k,i in desk.state["item"].items() if desk.is_service(k) and not retired(desk.state,k)}
    asked = [w for w in words(said) if w not in EMPTY]
    named = {k:len({w for w in asked if any(close(w,s) for s in words(r["title"]) if s not in EMPTY)}) for k,r in rows.items()}
    if most := max(named.values(),default=0):
        best = [k for k,n in named.items() if n == most]
        return best[0] if len(best) == 1 else None
    keys = list(rows)
    found = search({n:dict(rows[k],found=k) for n,k in enumerate(keys)},said)
    return found[0]["found"] if found else None


def listed(db, tenant, user, agent=""):
    """The open records first, then what was closed lately. Who only reads sees their own and those they help with."""
    desk = Desk(db,tenant,user,agent)
    mine = [told(desk,r) for r in read(db,tenant) if (not r["closed"] or desk.now-r["moved"] < SHOWN) and desk.sees(r)]
    return sorted(mine,key=lambda r:(bool(r["closed"]),ORDER.index(r["priority"]["value"]) if not r["closed"] else 0,-r["moved"].timestamp()))


def one(db, tenant, user, key, agent=""):
    desk, rows = Desk(db,tenant,user,agent), read(db,tenant)
    r = next((r for r in rows if r["id"] == key),None)
    if not r or not desk.sees(r):
        refuse(404,"Unknown incident, or not yours to read.")
    return told(desk,r,rows,True)


def register_incidents(app, identity, connect):
    @app.get("/incidents.js")
    def script(user=Depends(identity)):
        return FileResponse("incidents.js",media_type="text/javascript")

    def member(user=Depends(identity)):
        if role(user) not in ("administrator","editor","reviewer","reader"):
            refuse(403,"Sign in with a role to see incidents.")
        return user

    @app.get("/incidents")
    def show(user=Depends(member)):
        with connect() as db:
            return dict(incidents=listed(db,user.tenant,user))

    @app.post("/incidents/look")
    def ask(a:Ask,user=Depends(member)):
        """For the form: the services, the one that the words are about, and what is reported already."""
        from entitled import Who
        with connect() as db:
            desk = Desk(db,user.tenant,user)
            service = a.service or suggested(desk,a.said) or ""
            open_ = desk.same(read(db,user.tenant),service=service) if service else []
            mine = Who(db,user.tenant,desk.state).mine(db,user)
            return dict(services=sorted((dict(desk.item(k),mine=k in mine) for k in desk.state["item"] if desk.is_service(k) and not retired(desk.state,k)),key=lambda s:s["name"].casefold()),service=service,
                        # Who only reads does not get the words of somebody else.
                        open=[dict(id=str(r["id"]),since=r["since"],said=r["said"] if desk.sees(r) else "",cause=desk.named(r["cause"])) for r in open_])

    @app.post("/incidents")
    def send(n:New,user=Depends(member)):
        return report(connect,user,n)

    @app.get("/incidents/{key}")
    def record(key:UUID,user=Depends(member)):
        with connect() as db:
            return one(db,user.tenant,user,key)

    @app.post("/incidents/{key}/step")
    def act(key:UUID,s:Step,user=Depends(member)):
        return step(connect,user.tenant,user,key,s)

    @app.post("/incidents/{key}/lesson")
    def learn(key:UUID,l:Lesson,user=Depends(member)):
        """One sentence for the next time. It goes as an idea to who keeps the article, or to who looks after the CI."""
        import feedback
        with connect() as db:
            desk, r = Desk(db,user.tenant,user), next(iter(read(db,user.tenant,key)),None)
            if not r or not desk.helps(r):
                refuse(404,"Unknown incident, or not yours to change.")
            if not r["works"]:
                refuse(409,"First it has to work again.")
            helped = next((s["more"]["way"] for s in reversed(r["steps"]) if s["kind"] == "tried" and s["more"].get("helped") and s["more"].get("way","").startswith("article:")),"")
            article = helped[8:] or next((w["ref"] for w in desk.ways(r) if w["kind"] == "article"),"")
            target = ("article",article) if article else ("item",about(r))
            now = feedback.current(db,user.tenant,desk.state,*target) if target[1] else None
            if not now:
                refuse(422,"There is no article and no CI yet that this belongs to.")
            feedback.give(db,user.tenant,user.subject,None,feedback.New(kind="idea",target_kind=target[0],target=target[1],revision=now[1],text="It helped in an incident: "+l.said.strip()))
            add(db,r["id"],"learned",user.subject,l.said,name=now[0])
            return dict(name=now[0],article=bool(article))
