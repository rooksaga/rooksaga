"""Advice about connections: before one is saved, for the ones that exist, and for what an assistant suggests.
And about the class of a machine, if a tool knows better what it is.

Every rule speaks only if it can say what would be better. It never changes or refuses anything, a person decides.
The words and the classes are in model/advice.json. The same inventory always gets the same advice."""
import json
from pathlib import Path

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core import care
import doubles
import starter
from apps.kit import digest
from core.rights import manager
from core.inventory import RELATION_LABELS, Change, change, lifecycle, parents, relation_key, snapshot

RULES = json.loads((Path(__file__).with_name("model") / "advice.json").read_text(encoding="utf-8"))
SAYS, STOPS, AWAY = RULES["rules"], set(RULES["stops"]), set(RULES["away"])
SIGNS = {sign for row in starter.SET.values() for sign in row["signs"]}
# A longer way round is not a mistake that a person can see at a glance.
LONGEST = 8


class Look:
    """The inventory, read once for many questions. Without one connection, if that is the one in question."""
    def __init__(self, state, services=None):
        self.state, self.services = state, services or {}
        self.edges = {k:(e["subject"],e["name"],e["target"]) for k,e in state["relation"].items()
                      if e["active"] and all(x in state["item"] and lifecycle(state["item"][x]) != "retired" for x in (e["subject"],e["target"]))}
        self.out, self.on = {}, {}
        for s,n,t in self.edges.values():
            if n in STOPS:
                self.out.setdefault(s,[]).append((n,t))
            if n == "runs-on":
                self.on.setdefault(t,[]).append(s)
        self.all = set(self.edges.values())

    def name(self, key):
        return self.state["item"][key]["name"]

    def family(self, key):
        c = self.state["item"][key]["category"]
        return set(parents(self.state["class"],c)) if c in self.state["class"] else {c}

    def hosts(self, key):
        return [t for n,t in self.out.get(key,[]) if n == "runs-on"]

    def product(self, key):
        """What a program is a copy of: its software, or the known product in its name. The machine in the name does not count."""
        said = str(self.state["item"][key]["fields"].get("software") or "").casefold()
        machine = set().union(set(),*(starter.tokens(self.name(h)) for h in self.hosts(key)))
        return ({said} if said else set()) | (starter.tokens(self.name(key))-machine) & SIGNS

    def alike(self, a, b):
        """Whether two programs have the same words in the name, without their machines. One may say more: “Mail” and “Mail server”."""
        one, two = ({w for w in doubles.words(self.name(k)) if w not in doubles.JOINS}-{w for h in self.hosts(k) for w in doubles.words(self.name(h))} for k in (a,b))
        return bool(one and two and (one <= two or two <= one))

    def away(self, key):
        """Why this one is not in use: its own state, or that of the machine it runs on."""
        return next((lifecycle(self.state["item"][k]) for k in (key,*self.hosts(key)) if lifecycle(self.state["item"][k]) in AWAY),"")

    def circle(self, subject, name, target):
        """The way back from the target, if there is one: the CIs on it, starting with the subject."""
        ways, seen = [[target]], {target}
        while ways:
            way = ways.pop(0)
            for n,t in self.out.get(way[-1],[]):
                if (way[-1],n,t) == (subject,name,target):
                    continue
                if t == subject:
                    return [subject,*way]
                if t not in seen and len(way) < LONGEST:
                    seen.add(t); ways.append([*way,t])
        return []


def sentence(look, edge):
    return f"{look.name(edge[0])} {RELATION_LABELS.get(edge[1],edge[1])} {look.name(edge[2])}"


def row(look, rule, edge, about, text, better=None, ends=(), do="", ask=None):
    """ask: what only a person can say, with a name that is likely. better: the connection to save instead. ends: connections that it replaces. do: what the button says."""
    return dict(rule=rule,title=SAYS[rule]["title"],says=text,do=do,ask=ask,mark=digest([rule,*edge,*sorted(about)]),about=[dict(item=k,name=look.name(k)) for k in dict.fromkeys(about)],
                better=dict(subject=better[0],name=better[1],target=better[2],says=sentence(look,better)) if better else None,ends=[list(e) for e in ends])


def advise(look, subject, name, target):
    """What would be better than this connection, the most useful first. The connection may exist already or not."""
    edge, found, there = (subject,name,target), [], (subject,name,target) in look.all
    if subject == target or subject not in look.state["item"] or target not in look.state["item"]:
        return []
    names, mine, other = dict(subject=look.name(subject),target=look.name(target)), look.family(subject), look.family(target)
    order = lambda keys:sorted(keys,key=lambda k:(look.name(k).casefold(),k))

    def instead(rule, new, **more):
        have = (subject,"depends-on",new) in look.all
        text = SAYS[rule]["says"].format(**names,**more,new=look.name(new))+" "+SAYS[rule]["there" if have else "other"].format(**names,new=look.name(new))
        found.append(row(look,rule,edge,[subject,target,new],text,None if have else (subject,"depends-on",new),do="" if have and not there else "Remove this one" if have else "Use "+look.name(new)+" instead"))
    if name == "depends-on" and "Software" in other and (state := look.away(target)):
        same = [k for k in look.state["item"] if k != target and "Software" in look.family(k) and not look.away(k) and look.hosts(k)
                and (look.product(k) & look.product(target) or (subject,"depends-on",k) in look.all and look.alike(k,target))]
        # Only one that is in use can be meant. Among several, one that is connected already.
        new = [k for k in same if (subject,"depends-on",k) in look.all] or (same if len(same) == 1 else [])
        if new:
            instead("old",order(new)[0],old=look.name(target),state=care.STATES[state]["label"].lower())
    if name == "depends-on" and "Service" in mine and "Compute" in other:
        here = [k for k in look.on.get(target,[]) if "Software" in look.family(k)]
        new = [k for k in here if (subject,"depends-on",k) in look.all] or [k for k in here if does(look,k,subject)]
        if new:
            instead("between",order(new)[0])
        elif not here and other & set(RULES["missing"]):
            found.append(row(look,"missing",edge,[target,subject],SAYS["missing"]["says"].format(**names),ask=dict(machine=look.name(target),likely=likely(look,subject,target))))
    twins = [e for e in ((target,"supports",subject),(subject,"supports",target)) if name in STOPS and e in look.all]
    twins += [e for e in ((target,"depends-on",subject),(subject,"depends-on",target),(subject,"runs-on",target)) if name == "supports" and e in look.all]
    twins += [(subject,"runs-on",target)] if name == "depends-on" and (subject,"runs-on",target) in look.all else []
    # Of two that exist, only the one that says less is worth a look.
    for twin in twins[:1]:
        stronger = twin[1] == "supports"
        if not (stronger and there):
            found.append(row(look,"twice",edge,[subject,target],SAYS["twice"]["says"].format(first=sentence(look,twin))+" "+SAYS["twice"]["stronger" if stronger else "weaker"],
                             edge if stronger else None,[twin] if stronger else (),"Replace it" if stronger else "Remove this one" if there else ""))
    rule = RULES["backwards"].get(name)
    if rule and not found and mine & set(rule["from"]) and other & set(rule["to"]) and (target,name,subject) not in look.all:
        turned = (target,name,subject)
        found.append(row(look,"backwards",edge,[subject,target],SAYS["backwards"]["says"].format(**names,turned=sentence(look,turned)),turned,do="Turn it round"))
    if name in STOPS and (way := look.circle(subject,name,target)):
        found.append(dict(row(look,"circle",edge,way,SAYS["circle"]["says"].format(path=" → ".join(look.name(k) for k in [*way,subject]))),
                          # A circle is one thing, wherever somebody looks at it first.
                          mark=digest(["circle",*sorted(way)])))
    return found


def does(look, program, service):
    """Whether this program is known for the work of the service."""
    from applications import provides
    return any(service in provides(look.state,said,[service],look.services) for said in (look.state["item"][program]["fields"].get("software"),look.name(program)) if said)


def likely(look, service, machine):
    """The product that the name of the machine says, if it is known for the work of this service. Otherwise nothing."""
    from applications import provides
    from containers import spelled
    fits = [w for w in sorted(starter.tokens(look.name(machine)) & SIGNS) if service in provides(look.state,w,[service],look.services)]
    return spelled(fits[0]) if len(fits) == 1 else ""


def answers(db, tenant):
    return {r["mark"]:r for r in db.execute("SELECT DISTINCT ON (mark) mark,fine,actor,recorded_at FROM advice_answer WHERE tenant=%s ORDER BY mark,id DESC",(tenant,)).fetchall() if r["fine"]}


def reader(db, tenant, state):
    return Look(state,{k:d["item"] for k,d in starter.decisions(db,tenant).items() if d["item"]})


def odd(look):
    """Every connection worth a look, once and with its most useful advice."""
    found, seen = [], set()
    for edge in sorted(look.edges.values(),key=lambda e:(sentence(look,e).casefold(),e)):
        for r in advise(look,*edge)[:1]:
            if r["mark"] not in seen:
                seen.add(r["mark"])
                found.append(dict(r,subject=edge[0],name=edge[1],target=edge[2],what=sentence(look,edge),label=RELATION_LABELS.get(edge[1],edge[1]),
                                  subject_name=look.name(edge[0]),target_name=look.name(edge[2])))
    return found


def classes(look):
    """Machines whose class says something else than a tool that knows it. The first tool to report a machine often does not."""
    told, found, state = {}, [], look.state
    for ref,link in state["link"].items():
        row, key = state["source"].get(ref), link.get("target")
        if row and key in state["item"] and row.get("category") in RULES["told"]:
            told.setdefault(key,{}).setdefault(row["category"],set()).add(row.get("feed") or row.get("provider") or "A tool")
    for key,says in sorted(told.items(),key=lambda x:(look.name(x[0]).casefold(),x[0])):
        # Two tools that say two things are no advice, and a class below the one that is told fits.
        if len(says) != 1 or lifecycle(state["item"][key]) == "retired" or "Compute" not in look.family(key) or set(says) & look.family(key):
            continue
        (kind, sources), = says.items()
        now = state["item"][key]["category"]
        words = dict(name=look.name(key),source=" and ".join(sorted(sources)),told=kind,now=state["class"].get(now,{}).get("name",now))
        text = {k:v.format(**words) for k,v in SAYS["class"].items()}
        found.append(dict(rule="class",title=text["title"],says=text["says"],do="Change the class",ask=None,mark=digest(["class",key,now,kind]),about=[dict(item=key,name=words["name"])],
                          better=dict(category=kind,says=text["better"]),ends=[],subject=key,name="",target="",what=words["name"],label="",subject_name=words["name"],target_name=""))
    return found


def about(state, c):
    """A proposed connection that is worth a look carries the same advice as one that exists."""
    return next((r["says"] for r in advise(Look(state),c["subject"],relation_key(c["name"]),c["target"])[:1]),"")


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    subject: str = Field(max_length=128)
    name: str = Field(max_length=255)
    target: str = Field(max_length=128)


class Answer(Pair):
    mark: str = Field(max_length=128)
    answer: str = Field(pattern="^(better|fine|again)$")
    reason: str = Field(default="", max_length=1000)
    # Which application does the work, if the advice asks for it.
    application: str = Field(default="", max_length=120)


def register_advice(app, identity, connect):
    @app.get("/advice.js")
    def script(user=Depends(identity)):
        return FileResponse("advice.js",media_type="text/javascript")

    def allowed(user):
        if not manager(user):
            raise HTTPException(403,"Administrator required")

    @app.get("/inventory/advice")
    def show(user=Depends(identity)):
        """The classes and connections that exist and look unusual, and the ones a person called right."""
        with connect() as db:
            look, said = reader(db,user.tenant,snapshot(db,user.tenant)), answers(db,user.tenant)
            rows = classes(look)+odd(look)
        return dict(manager=manager(user),odd=[r for r in rows if r["mark"] not in said],fine=[dict(r,by=said[r["mark"]]["actor"],at=said[r["mark"]]["recorded_at"]) for r in rows if r["mark"] in said])

    @app.post("/inventory/advice/before")
    def before(p: Pair, user=Depends(identity)):
        """What a person should know before saving. Nothing is stored."""
        allowed(user)
        with connect() as db:
            return dict(advice=advise(reader(db,user.tenant,snapshot(db,user.tenant)),p.subject,relation_key(p.name) or p.name,p.target))

    @app.post("/inventory/advice")
    def decide(a: Answer, user=Depends(identity)):
        """Does what one advice says, or remembers that the connection is right. The advice is worked out again first."""
        allowed(user)
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            look, edge = reader(db,user.tenant,state), (a.subject,relation_key(a.name) or a.name,a.target)
            about = not a.name and not a.target
            advice = next((r for r in (classes(look) if about else advise(look,*edge)) if r["mark"] == a.mark),None)
            if not advice:
                raise HTTPException(409,"This has changed. Look at it again.")
            if a.answer != "better":
                if not about and edge not in look.all:
                    raise HTTPException(422,"This connection is not saved.")
                db.execute("INSERT INTO advice_answer(tenant,mark,fine,actor) VALUES (%s,%s,%s,%s)",(user.tenant,a.mark,a.answer == "fine",user.subject))
                return dict(done=a.answer)
            if about:
                item = state["item"][a.subject]
                # Only the class changes. The purpose stays, because it stands where another change has its reason.
                change(db,user,state,Change(revision=state["revision"],kind="item",ref=a.subject,name=item["name"],category=advice["better"]["category"],place=item["place"],fields=item["fields"],reason=item["reason"]),None)
                return dict(done="better",saved=advice["better"]["says"],ended=[])
            better, there = advice["better"], edge in look.all
            if advice["ask"]:
                name = " ".join(a.application.split())
                if not name or not there:
                    raise HTTPException(422,"Write the name of the application.")
                import applications
                taken = any(i["name"].casefold() == name.casefold() and lifecycle(i) != "retired" for i in state["item"].values())
                called = f"{name} on {look.name(a.target)}" if taken else name
                applications.save(db,user,applications.Named(machine=a.target,software=name,name=called,purpose="Provides "+look.name(a.subject),services=[a.subject]),
                                  dict(services=[dict(item=a.subject)],known=[],names=[],why=f"A person said that {name} does this on {look.name(a.target)}"))
                return dict(done="better",saved=f"{look.name(a.subject)} depends on {called}, which runs on {look.name(a.target)}",ended=[sentence(look,edge)])
            if not advice["do"]:
                raise HTTPException(422,"There is nothing to change by itself here.")
            reason = a.reason.strip() or advice["title"]+". "+advice["says"]
            ends = [tuple(e) for e in advice["ends"]]+([edge] if there and (not better or (better["subject"],better["name"],better["target"]) != edge) else [])

            def save(e, action):
                change(db,user,state,Change(revision=state["revision"],kind="relation",action=action,subject=e[0],name=e[1],target=e[2],reason=reason[:1000]),None)
            if better:
                save((better["subject"],better["name"],better["target"]),"")
            for e in ends:
                save(e,"undo")
        return dict(done="better",saved=better["says"] if better else "",ended=[sentence(look,e) for e in ends])
