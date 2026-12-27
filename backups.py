"""Which copies exist, where they end up, and whether they would help. Rooksaga itself copies and deletes nothing.

A plan says what is copied to where. The rest is worked out: what is inside the copy of something else, where a copy
is copied again, and whether one failure takes the original and every copy. A plan alone proves nothing, a tested
restore does."""
from datetime import date, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import care
import clock
import copy_jobs
from copied import Seen, span
from auth import role
from inventory import parents, resolve, retired, snapshot

WHAT = {"machine":"Whole machine","export":"Its own export","database":"Database","files":"Files"}
HELPS = {"machine":"Brings everything back as it was, on a similar host.","export":"Brings data and settings back into a fresh installation. Says nothing about the rest of the machine.",
         "database":"Brings the data back. The software has to be there again first.","files":"Brings single files back."}
# If the second one is lost, the first one is lost too. A cable or a network takes no data with it.
CARRIES = {"runs-on","part-of"}
DEEP = 6


def refuse(status, text):
    raise HTTPException(status,text)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Exception_(Strict):
    item: str = Field(min_length=1,max_length=64)
    reason: str = Field(min_length=1,max_length=300,pattern=r"^[^\x00]*$")


class Plan(Strict):
    # One item, or everything that runs on it.
    target: str = Field(min_length=1,max_length=64)
    group: bool = False
    what: Literal[tuple(WHAT)]
    store: str = Field(min_length=1,max_length=64)
    hours: int = Field(ge=1,le=24*366)
    keep_days: int | None = Field(default=None,ge=1,le=36600)
    test_months: int = Field(default=0,ge=0,le=60)
    key: Literal["","none","elsewhere","only here"] = ""
    article: str = Field(default="",max_length=36)
    # A shared rule. While a plan follows one, how often, how long and how often tested come from there.
    rule: str = Field(default="",max_length=36)
    exceptions: list[Exception_] = Field(default_factory=list,max_length=200)
    active: bool = True


class Save(Plan):
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    reason: str = Field(min_length=1,max_length=1000,pattern=r"^[^\x00]*$")


class Rule(Strict):
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    name: str = Field(min_length=1,max_length=80,pattern=r"^[^\x00]*$")
    hours: int = Field(ge=1,le=24*366)
    keep_days: int | None = Field(default=None,ge=1,le=36600)
    test_months: int = Field(default=0,ge=0,le=60)
    active: bool = True
    reason: str = Field(min_length=1,max_length=1000,pattern=r"^[^\x00]*$")
    # The plans the person saw before saving. Others that follow it by now need another look.
    seen: list[UUID] = Field(default_factory=list,max_length=1000)


class Belongs(Strict):
    source: str = Field(max_length=64)
    connection: str = Field(max_length=63)
    # Without a copy it is about the server itself. Without a CI it is none of ours.
    copy_: str = Field(default="",max_length=600,alias="copy")
    item: str = Field(default="",max_length=64)


class Proof(Strict):
    record: UUID
    item: str = Field(min_length=1,max_length=64)
    tested_on: date
    worked: bool
    minutes: int | None = Field(default=None,ge=0,le=100000)
    note: str = Field(default="",max_length=1000,pattern=r"^[^\x00]*$")


FROM_RULE = ("hours","keep_days","test_months")


def saved(db, tenant):
    """Plans and rules, each with its latest revision. A rule has a name, a plan has none."""
    found = {}, {}
    for r in db.execute("SELECT DISTINCT ON (record) * FROM backup_revision WHERE tenant=%s ORDER BY record,revision DESC",(tenant,)):
        key = str(r["record"])
        found["name" in r["body"]][key] = dict(r["body"],record=key,revision=r["revision"],reason=r["reason"],actor=r["actor"],recorded_at=r["recorded_at"])
    for p in found[0].values():
        rule = found[1].get(p.get("rule",""))
        if rule:
            p.update({k:rule[k] for k in FROM_RULE},rule_name=rule["name"])
    copy_jobs.fill(db,tenant,found[0].values())
    return found


def plans(db, tenant, ended=False):
    return {k:p for k,p in saved(db,tenant)[0].items() if ended or p["active"]}


def proofs(db, tenant):
    found = {}
    for r in db.execute("SELECT * FROM backup_proof WHERE tenant=%s ORDER BY tested_on,id",(tenant,)):
        found.setdefault(str(r["record"]),[]).append(r)
    return found


class Copies:
    """Everything about copies for one state of the inventory. Nothing here asks a tool. seen: what backup servers said last."""
    def __init__(self, state, plans, seen=None):
        self.state, self.plans, self.seen, self.up, self.on = state, plans, seen, {}, {}
        for e in state["relation"].values():
            if e["active"] and e["name"] in CARRIES:
                self.up.setdefault(e["subject"],set()).add(e["target"])
                if e["name"] == "runs-on":
                    self.on.setdefault(e["target"],set()).add(e["subject"])
        self.direct, self.left = {}, {}
        for p in plans.values():
            for item in self.members(p):
                self.direct.setdefault(item,[]).append(p)
        for p in plans.values():
            for item in copy_jobs.belong(state,p["left"]) if p.get("job") else ():
                if item not in self.direct and self.usable(item):
                    self.left[item] = p["job"]["title"]+" leaves it out."

    def usable(self, key):
        return key in self.state["item"] and not retired(self.state,key)

    def without(self, key):
        """Somebody decided that it goes without a copy."""
        need, why = self.needs(key)
        return key not in self.direct and need == "no" and bool(why)

    def members(self, p):
        if p.get("job"):
            return {i for i in copy_jobs.belong(self.state,p["taken"]) if self.usable(i)}
        if not p["group"]:
            return {p["target"]} if self.usable(p["target"]) else set()
        left_out = {x["item"] for x in p["exceptions"]}
        return {i for i in self.on.get(p["target"],()) if self.usable(i) and i not in left_out}

    def falls_with(self, key):
        """The item and everything it stands on."""
        found, queue = {key}, [key]
        while queue:
            for above in self.up.get(queue.pop(),()):
                if above not in found:
                    found.add(above)
                    queue.append(above)
        return found

    def inside(self, key):
        """The machine that a program runs on. Whoever copies the machine copies the program too, so nobody has to plan for it."""
        kinds = self.state["class"], self.state["item"]
        seen = set()
        while key not in seen and "Software" in parents(kinds[0],kinds[1][key]["category"]):
            seen.add(key)
            on = [t for t in sorted(self.up.get(key,())) if key in self.on.get(t,()) and self.usable(t)]
            if len(on) != 1:
                return None
            key = on[0]
        return key if seen and key not in seen else None

    def name(self, key):
        return self.state["item"][key]["name"] if key in self.state["item"] else "A CI that is not there any more"

    def of(self, key):
        """Every copy of an item with the way to it and the age it can have at most."""
        found, circle = [], []
        def follow(at, hours, via, seen):
            own = [(p,"") for p in self.direct.get(at,())]
            # What runs on a machine is inside the copy of the machine.
            own += [(p,above) for above in sorted(self.falls_with(at)-{at}) for p in self.direct.get(above,()) if p["what"] == "machine"]
            for p,inside in own:
                store = p["store"]
                if store in seen:
                    circle.append(self.name(store))
                    continue
                if len(via) >= DEEP or not self.usable(store):
                    continue
                step = dict(record=p["record"],what=p["what"],inside=inside,store=store,hours=p["hours"])
                found.append(dict(record=p["record"],what=(via[0]["what"] if via else p["what"]),store=store,name=self.name(store),inside=via[0]["inside"] if via else inside,
                                  again=len(via),hours=hours+p["hours"],keep_days=p["keep_days"],key=p["key"],article=p["article"],steps=[*via,step]))
                follow(store,hours+p["hours"],[*via,step],seen | {store})
        follow(key,0,[],{key})
        # The same place by a shorter way says it all.
        best = {}
        for c in sorted(found,key=lambda c:(c["again"],c["hours"])):
            best.setdefault((c["store"],c["what"]),c)
        return list(best.values()), sorted(set(circle))

    def needs(self, key, lasting=()):
        """yes, optional or no by the care plan, and a reason if somebody decided otherwise."""
        if key in self.left:
            return "no", self.left[key]
        return next((p["value"],p["reason"]) for p in care.plan(self.state["item"][key],key in lasting,care.holds(parents(self.state["class"],self.state["item"][key]["category"]))) if p["part"] == "backup")

    def places(self, keys):
        """Whether all of them are known to stand in one place."""
        rows = [set(parents(self.state["place"],self.state["item"][k]["place"])) if self.state["item"][k].get("place") else None for k in keys]
        ends = [self.state["item"][k].get("place") for k in keys]
        return all(rows) and any(all(e in r for r in rows) for e in ends)

    def judge(self, key, proven, today, lasting=()):
        """What a person should know, the worst first. gap: something is missing. note: good to know."""
        copies, circle = self.of(key)
        around = self.inside(key)
        own = self.seen.last(key) if self.seen else None
        real = own or (self.seen.last(around) if self.seen and around else None)
        stands = [("gap",text) for _,text,_ in self.seen.about(key,self.direct.get(key,()))] if self.seen else []
        need, why = self.needs(key,lasting)
        said = []
        if need == "no" and why:
            said.append(("note","No backup, on purpose: "+why))
        if not copies and self.without(key):
            return dict(status="on purpose",need=need,copies=[],said=said,independent=0,real=real)
        if not copies and real:
            said += [*stands,("note",f"It is inside the copy of {self.name(around)}." if not own else "No plan says how often it should be copied.")]
            return dict(status="weak" if stands else "found",need=need,copies=[],said=sorted(said,key=lambda s:s[0] != "gap"),independent=0,real=real)
        if not copies:
            if need == "yes":
                said.append(("gap",f"It is saved together with {self.name(around)}, and no copy of {self.name(around)} is known." if around else "No copy of this is known, and it should have a backup."))
            return dict(status="gap" if need == "yes" else "on purpose" if need == "no" and why else "not needed",need=need,copies=[],said=said,independent=0,real=None)
        base, stores = self.falls_with(key), [self.falls_with(c["store"]) for c in copies]
        common = base & set.intersection(*stores)
        if common:
            said.append(("gap","One failure takes everything: the original and every copy stand on "+", ".join(sorted(self.name(k) for k in common))+"."))
        apart = []
        for c,s in zip(copies,stores):
            if not s & base and not any(s & other for other in apart):
                apart.append(s)
        shared = {k for k in set.union(*stores)-base if sum(k in s for s in stores) > 1}
        hits = {k:frozenset(n for n,x in enumerate(stores) if k in x) for k in shared}
        for k in sorted(shared,key=self.name):
            # Several things that take the same copies are one weak point. The one nearest to the copies is named.
            if any(o != k and hits[o] == hits[k] and k in self.falls_with(o) for o in shared):
                continue
            hit = list(dict.fromkeys(c["name"] for n,c in enumerate(copies) if n in hits[k]))
            left = list(dict.fromkeys(c["name"] for n,c in enumerate(copies) if n not in hits[k]))
            if hit != [self.name(k)]:
                said.append(("note",f"{' and '.join(hit)} {'stands' if len(hit) == 1 else 'stand'} on {self.name(k)}. If it fails, "+("only "+", ".join(left)+(" is" if len(left) == 1 else " are")+" left." if left else "no copy is left.")))
        if not common and self.places([key,*(c["store"] for c in copies)]):
            said.append(("note","The original and every copy are in the same place."))
        if all(c["key"] == "only here" for c in copies):
            said.append(("gap","The key for the copy exists only on the CI itself. Keep it somewhere else too."))
        for c in copies:
            for a,b in zip(c["steps"],c["steps"][1:]):
                keep = self.plans[a["record"]]["keep_days"]
                if keep and keep*24 < b["hours"]:
                    said.append(("gap",f"{self.name(a['store'])} keeps copies for {keep} days, but is copied only every {span(b['hours'])}. Some are never taken along."))
        if circle:
            said.append(("note","The copies go in a circle: "+", ".join(circle)+" is copied back to where it came from. That adds nothing."))
        tests = [t for c in copies for t in proven.get(c["record"],()) if t["item"] == key or not self.plans[c["record"]]["group"] or t["item"] in self.members(self.plans[c["record"]])]
        last = max(tests,key=lambda t:(t["tested_on"],t["id"]),default=None)
        if not last:
            said.append(("note","Planned, not confirmed: nobody has tried to bring it back yet."))
        elif not last["worked"]:
            said.append(("gap",f"The last try to bring it back failed, on {last['tested_on']}."))
        said = list(dict.fromkeys(stands+said))
        weak = any(level == "gap" for level,_ in said)
        return dict(status="weak" if weak else "proven" if last else "planned",need=need,copies=copies,said=sorted(said,key=lambda s:s[0] != "gap"),independent=len(apart),real=real,
                    last=last and dict(on=last["tested_on"],worked=last["worked"],minutes=last["minutes"],note=last["note"],same=last["item"] == key,item=self.name(last["item"])))


def lasting(db, tenant):
    """Items of which somebody said that a loss could not be made good."""
    import questions
    return {item for (item,key),v in questions.told(questions.read(db,tenant)).items() if key == "loss" and v["value"] == "yes"}


def due(copies, proven, today):
    """Plans whose restore should be tried again. Never tried counts from the day of the plan."""
    for p in copies.plans.values():
        if p["test_months"] and copies.members(p):
            last = max((t["tested_on"] for t in proven.get(p["record"],()) if t["worked"]),default=None)
            on = (last or clock.day_of(p["recorded_at"]))+timedelta(days=round(p["test_months"]*30.4))
            if on <= today:
                yield p, on, last


def title(copies, p):
    if p.get("job"):
        return p["job"]["title"]+" → "+copies.name(p["store"])
    return WHAT[p["what"]]+" · "+("everything on " if p["group"] else "")+copies.name(p["target"])+" → "+copies.name(p["store"])


def for_agent(db, tenant, state, key):
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    c = Copies(state,plans(db,tenant),Seen(db,tenant,state))
    j = c.judge(key,proofs(db,tenant),today,lasting(db,tenant))
    return dict(status=j["status"],should_have_one=j["need"] == "yes",warnings=[t for _,t in j["said"]],
                copies=[dict(what=WHAT[x["what"]],helps=HELPS[x["what"]],stored_in=dict(id=x["store"],name=x["name"]),at_most_old=span(x["hours"]),article=x["article"] or None) for x in j["copies"]],
                last_copy=j["real"] and dict(made=j["real"]["at"],on=j["real"]["server"],known_since=j["real"]["read_at"],checked_and_readable=(j["real"]["checked"] or {}).get("worked")),
                note="A plan, not a promise. last_copy is what a backup server really holds. Without it nobody knows whether a copy was made.")


def register_backups(app, identity, connect):
    from integrations import manager

    def look(db, user):
        state = snapshot(db,user.tenant)
        resolve(state)
        return state, Copies(state,plans(db,user.tenant),Seen(db,user.tenant,state)), proofs(db,user.tenant), db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"], lasting(db,user.tenant)

    @app.get("/backups.js")
    def script(user=Depends(identity)):
        return FileResponse("backups.js",media_type="text/javascript")

    @app.get("/backups")
    def show(user=Depends(identity)):
        with connect() as db:
            state, copies, proven, today, keep = look(db,user)
            jobs = copy_jobs.Jobs(db,user.tenant,state,copies.seen,copies.plans)
            rules = [r for r in saved(db,user.tenant)[1].values() if r["active"]]
            from articles import PUBLIC
            read = [[str(a["article"]),a["title"]] for a in db.execute(f"SELECT article,title FROM ({PUBLIC}) a WHERE status='published' ORDER BY title",(user.tenant,))]
        rows, hosts = [], {}
        for key,item in state["item"].items():
            if retired(state,key) or not care.holds(parents(state["class"],item["category"])) and key not in copies.direct and copies.needs(key,keep)[0] != "yes":
                continue
            j = copies.judge(key,proven,today,keep)
            host = next((e["target"] for e in state["relation"].values() if e["active"] and e["name"] == "runs-on" and e["subject"] == key),"")
            # A program is saved with the machine under it, so the machine is the line. Unless it has a plan or a copy of its own, or the machine goes without on purpose.
            around = None if key in copies.direct or copies.seen.last(key) else copies.inside(key)
            if around and not retired(state,around) and copies.judge(around,proven,today,keep)["status"] not in ("on purpose","not needed"):
                continue
            rows.append(dict(item=key,name=item["name"],status=j["status"],independent=j["independent"],said=[t for level,t in j["said"] if level == "gap"][:1],host=host))
            if j["status"] == "gap":
                hosts.setdefault(host,[]).append(key)
        seen, boss = copies.seen, manager(user)
        import copied
        return dict(offers=[dict(id=k,name=a.manifest["name"]) for k,a in copied.sources().items()] if boss and not seen.servers else [],servers=[{k:s[k] for k in ("source","connection","title","item","read_at","problem","paused","count")} for s in seen.servers],
                    # Names of machines that the inventory does not have, and what could be written down, are for those who can do it.
                    unknown=[dict(source=c["server"]["source"],connection=c["server"]["connection"],server=c["server"]["title"],copy=c["copy"],name=c["name"],number=c["number"],store=c["store"],last=c["last"],maybe=c["maybe"])
                             for c in sorted(seen.open,key=lambda c:c["last"],reverse=True)] if boss else [],
                    suggested=[dict(p,title=title(copies,p)) for p in seen.suggested(copies,jobs.busy)] if boss else [],
                    jobs=jobs.show(copies) if boss else [],closed=jobs.closed if boss else [],
                    manager=boss,can_test=role(user) in ("administrator","editor","reviewer"),items=sorted(rows,key=lambda r:(r["name"].casefold(),r["item"])),
                    without=[dict(host=h,name=copies.name(h) if h else "",items=v) for h,v in sorted(hosts.items(),key=lambda x:(-len(x[1]),x[0]))],
                    articles=read,rules=[dict(r,every=span(r["hours"]),plans=[dict(record=p["record"],title=title(copies,p)) for p in copies.plans.values() if p.get("rule") == r["record"]])
                                         for r in sorted(rules,key=lambda r:r["name"].casefold())],
                    plans=[dict({k:v for k,v in p.items() if k not in ("job","taken","left")},job=copy_jobs.brief(p),title=title(copies,p),members=len(copies.members(p)),items=sorted(copies.members(p),key=copies.name),every=span(p["hours"]),tests=[dict(on=t["tested_on"],worked=t["worked"],minutes=t["minutes"],item=copies.name(t["item"]),note=t["note"],by=t["actor"])
                                for t in reversed(proven.get(p["record"],[]))][:5]) for p in sorted(copies.plans.values(),key=lambda p:title(copies,p).casefold())])

    @app.get("/backups/item/{ref}")
    def one(ref:str,user=Depends(identity)):
        with connect() as db:
            state, copies, proven, today, keep = look(db,user)
        if ref not in state["item"]:
            refuse(404,"Unknown CI")
        j = copies.judge(ref,proven,today,keep)
        return dict(j,said=[dict(level=l,text=t) for l,t in j["said"]],copies=[dict(what=WHAT[c["what"]],helps=HELPS[c["what"]],store=c["store"],name=c["name"],old=span(c["hours"]),again=c["again"],
                    inside=copies.name(c["inside"]) if c["inside"] else "",article=c["article"]) for c in j["copies"]],manager=manager(user))

    @app.post("/backups")
    def save(s:Save,user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('backup'))",(user.tenant,))
            state, (known, rules) = snapshot(db,user.tenant), saved(db,user.tenant)
            old = known.get(str(s.record)) if s.record else None
            if bool(s.record) != bool(old) or s.revision != (old["revision"] if old else 0):
                refuse(409,"This plan changed. Reload before saving.")
            body = s.model_dump(mode="json",exclude={"record","revision","reason"})
            job = (old or {}).get("job")
            if job:
                # What the job says is changed in the job. Here a person adds only what the job does not know.
                body.update({k:old[k] for k in ("target","group","what","store","hours")},rule="",exceptions=[],job=job)
                s = Save(**{k:v for k,v in body.items() if k != "job"},record=s.record,revision=s.revision,reason=s.reason)
            if s.active:
                c = Copies(state,{})
                if not c.usable(s.target) or not c.usable(s.store):
                    refuse(422,"Choose what is copied, and where to. Both must be CIs in use.")
                if s.target == s.store and not s.group and not job:
                    refuse(422,"A copy on the CI itself is lost together with it. Choose another place.")
                if s.exceptions and not s.group or len({x.item for x in s.exceptions}) != len(s.exceptions) or not {x.item for x in s.exceptions} <= c.on.get(s.target,set()):
                    refuse(422,"Exceptions are single machines that run on this host.")
                if s.rule and not rules.get(s.rule,{}).get("active"):
                    refuse(422,"Choose a rule that is in use.")
                if s.article:
                    from articles import PUBLIC
                    try:
                        found = db.execute(f"SELECT 1 FROM ({PUBLIC}) a WHERE status='published' AND article=%s",(user.tenant,UUID(s.article))).fetchone()
                    except ValueError:
                        found = None
                    if not found:
                        refuse(422,"Choose a published article.")
                same = None if job else next((p for k,p in known.items() if p["active"] and not p.get("job") and k != str(s.record) and all(p[f] == body[f] for f in ("target","group","what","store"))),None)
                if same:
                    refuse(409,"There is a plan for this already. Change that one.")
            key = s.record or uuid4()
            db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor) VALUES (%s,%s,%s,%s,%s,%s)",(user.tenant,key,s.revision+1,Jsonb(body),s.reason,user.subject))
        return {"record":key}

    copy_jobs.register(app,identity,connect)

    @app.post("/backups/rules")
    def save_rule(s:Rule,user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('backup'))",(user.tenant,))
            known, rules = saved(db,user.tenant)
            old = rules.get(str(s.record)) if s.record else None
            if bool(s.record) != bool(old) or s.revision != (old["revision"] if old else 0):
                refuse(409,"This rule changed. Reload before saving.")
            follow = {k for k,p in known.items() if s.record and p["active"] and p.get("rule") == str(s.record)}
            if follow and not s.active:
                refuse(422,"Plans still follow this rule. Give them another one first.")
            if not follow <= {str(k) for k in s.seen}:
                refuse(409,"More plans follow this rule by now. Reload and look at them first.")
            if s.active and any(r["active"] and k != str(s.record) and r["name"].casefold() == s.name.casefold() for k,r in rules.items()):
                refuse(409,"There is a rule with this name already.")
            key = s.record or uuid4()
            db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor) VALUES (%s,%s,%s,%s,%s,%s)",
                       (user.tenant,key,s.revision+1,Jsonb(s.model_dump(mode="json",exclude={"record","revision","reason","seen"})),s.reason,user.subject))
        return {"record":key}

    @app.post("/backups/belongs")
    def belongs(b:Belongs,user=Depends(identity)):
        """A person says which CI a copy belongs to, or which CI the server is."""
        if not manager(user):
            refuse(403,"Administrator required")
        with connect() as db:
            state = snapshot(db,user.tenant)
            if (b.item or not b.copy_) and (b.item not in state["item"] or retired(state,b.item)):
                refuse(422,"Choose a CI that is in use.")
            told = db.execute("SELECT copies FROM copy_seen WHERE tenant=%s AND source=%s AND connection=%s",(user.tenant,b.source,b.connection)).fetchone()
            if not told or b.copy_ and b.copy_ not in {c["copy"] for c in told["copies"]}:
                refuse(409,"The server does not name this copy any more. Reload the page.")
            db.execute("INSERT INTO copy_choice(tenant,source,connection,copy,item,actor) VALUES (%s,%s,%s,%s,%s,%s)",(user.tenant,b.source,b.connection,b.copy_,b.item,user.subject))
        return {"message":"Saved."}

    @app.post("/backups/tested")
    def tested(p:Proof,user=Depends(identity)):
        """Somebody brought a copy back, or tried to."""
        if role(user) not in ("administrator","editor","reviewer"):
            refuse(403,"Reviewer role required")
        with connect() as db:
            known = plans(db,user.tenant).get(str(p.record))
            today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            if not known or p.item not in Copies(snapshot(db,user.tenant),{str(p.record):known}).members(known):
                refuse(422,"Choose something that this plan copies.")
            if not date(2000,1,1) <= p.tested_on <= today:
                refuse(422,"Choose the day of the test. It cannot be in the future.")
            if not p.worked and not p.note:
                refuse(422,"Say what went wrong, so somebody can repair it.")
            db.execute("INSERT INTO backup_proof(tenant,record,item,tested_on,worked,minutes,note,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                       (user.tenant,p.record,p.item,p.tested_on,p.worked,p.minutes,p.note,user.subject))
        return {"saved":True}
