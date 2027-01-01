"""Applications that answer behind a proxy or run in containers. Each becomes a CI of its own between the service and the machine.

A tool reports which name leads to which machine, and an app says what answers there and in which version. A log collector
names the containers. Together that is a suggestion, and a person decides. After that the version is a reported fact of the CI, read again every day."""
from datetime import timedelta
from hashlib import sha256
import logging
import os
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core import care
import containers
from core import texts
import public_names
import signins
from core.appstate import current, having
from core.oidc_plugin import origin
from core.rights import manager
import starter
from core import textmodel
import versions
from core import websites
from core.inventory import FAMILY, Care, Change, change, edges, parents, programs, retired, snapshot

log = logging.getLogger("rooksaga.applications")
# The app that asks an application what it is. Its answers and records carry its id.
APP, SOURCE = next(iter(having("versions.read").items()))
FRESH, SELDOM, AGAIN = timedelta(hours=23), timedelta(days=7), timedelta(hours=3)
# At most this many names in one step, so that nobody waits long for anything else.
MOST = 40
CLASS = "Application instance"
SERVICES = ("Business service","Technical service")
# The first part of a name often says what a copy is for. It is only filled in, a person decides.
HINT = {"dev":"development","development":"development","test":"test","staging":"test"}


def own():
    """Rooksaga itself: (its name, its software and version). It asks nobody, because it knows."""
    version = os.getenv("BUILD_VERSION","")
    return websites.host(urlsplit(origin()).hostname), ("Rooksaga",version if SOURCE.VERSION.fullmatch(version) else "")


def answers(db, tenant):
    """The last good answer for each name, and the last one of all."""
    good = {r["name"]:r for r in db.execute("SELECT DISTINCT ON (name) * FROM app_answer WHERE tenant=%s AND problem='' ORDER BY name,id DESC",(tenant,)).fetchall()}
    last = {r["name"]:r for r in db.execute("SELECT DISTINCT ON (name) * FROM app_answer WHERE tenant=%s ORDER BY name,id DESC",(tenant,)).fetchall()}
    return good, last


def running(db, tenant, state):
    """What answers on which machine: (machine, software) to its names, versions and the tool that reported the way."""
    # Rooksaga knows itself without the app. Everything else is asked, so an administrator has to want that.
    on, here = current(db,tenant,APP)["enabled"], own()[0]
    good, found = answers(db,tenant)[0], {}
    for name,r in sorted(public_names.known(db,tenant,state).items()):
        said = good.get(name) if on or name == here else None
        if r["answers"] and said and said["software"] and not retired(state,r["item"]):
            row = found.setdefault((r["item"],said["software"]),dict(names=[],versions=[],source=r["source"],read_at=said["recorded_at"]))
            row["names"].append(name)
            if said["version"] and said["version"] not in row["versions"]:
                row["versions"].append(said["version"])
    have, left_out = recorded(state), choices(db,tenant)
    # The same application behind a proxy and in containers is one suggestion.
    for (machine,software),r in containers.running(db,tenant,state)[0].items():
        if retired(state,machine):
            continue
        # Its image can say another name than the containers did before. What somebody decided under that name still counts.
        # Not if each container has a CI of its own name: then the image says what they all are.
        software = software if by_name(state,machine,r) else next((a for a in (software,*r["also"]) if (machine,a.casefold()) in have or (machine,a) in left_out),software)
        same = next((k for k in found if k[0] == machine and k[1].casefold() == software.casefold()),None)
        if same:
            found[same].update({k:r[k] for k in ("containers","own","heard","quiet","word","apart","brief")})
            if not found[same]["versions"]:
                found[same].update(versions=r["versions"],told=versions.CONTAINER)
        else:
            found[machine,software] = r
    # What people sign in to under a name of its own, if nothing else says what answers there.
    people = signins.known(db,tenant)
    where, noted = (public_names.known(db,tenant,state), written(state)) if people else ({},{})
    single = only(state,where,people)
    for name,r in people.items():
        at = where.get(name)
        if not at or not at["answers"] or retired(state,at["item"]) or name in noted or name in single or any(name in f["names"] for f in found.values()):
            continue
        machine = at["item"]
        same = next((k for k in found if k[0] == machine and k[1].casefold() == r["name"].casefold()),(machine,r["name"]))
        found.setdefault(same,dict(names=[],versions=[],source=r["source"],read_at=None))["names"].append(name)
    return found


def only(state, where, people):
    """Web address to the one program on a machine, if people sign in to one address there and no more. Then both are the same,
    even if the access provider calls it by another name."""
    names, there = {}, {}
    for name in people:
        if (at := where.get(name)) and at["answers"]:
            names.setdefault(at["item"],[]).append(name)
    for k,m in edges(state,"runs-on"):
        if k in programs(state):
            there.setdefault(m,set()).add(k)
    return {n[0]:next(iter(there[m])) for m,n in names.items() if len(n) == 1 and len(there.get(m,())) == 1}


def written(state):
    """Web address to the program on which a person wrote it down."""
    return {websites.host(n):k for k in programs(state) for n in str(state["item"][k]["fields"].get("web_addresses") or "").split(", ") if n}


def addressed(db, tenant):
    """Web address to the application that answers there, if it has a CI."""
    state = snapshot(db,tenant)
    said, result = feed(db,tenant), written(state)
    for row in said["app"].discover(None)[0] if said else ():
        for name in row["fields"].get("web_addresses","").split(", "):
            if name:
                result.setdefault(name,row["item"])
    if people := signins.known(db,tenant):
        for name,k in only(state,public_names.known(db,tenant,state),people).items():
            result.setdefault(name,k)
    return result


def software_of(state, key):
    """What it is a copy of. Without a word about it the name counts: a program that a person recorded as Star Map is Star Map."""
    return str(state["item"][key]["fields"].get("software") or state["item"][key]["name"]).casefold()


def recorded(state):
    """(machine, software) to the CI that stands for it: a program with this software that runs on this machine."""
    on = edges(state,"runs-on")
    return {(m,software_of(state,k)):k for k in programs(state) for s,m in on if s == k}


def by_name(state, machine, r):
    """CI to version, if every container of this product has a CI of its own name on this machine. Otherwise nothing."""
    if not r.get("own"):
        return {}
    here = {s for s,m in edges(state,"runs-on") if m == machine}
    on = {state["item"][k]["name"].casefold():k for k in programs(state) if k in here}
    return {on[n.casefold()]:version for n,version in r["own"].items()} if all(n.casefold() in on for n in r["own"]) else {}


def product(state, key, facts):
    """Which software this is an instance of: what a person wrote, or what a tool sees now. Empty if nobody knows, or if it is none."""
    item = state["item"][key]
    if item["category"] not in state["class"] or CLASS not in parents(state["class"],item["category"]):
        return ""
    return str(item["fields"].get("software") or next((f["value"] for f in facts.get(key,[]) if f["attribute"] == "software" and f["state"] == "seen"),""))


def products(state, facts):
    return {k:said for k in programs(state) if (said := product(state,k,facts))}


def for_inventory(db, tenant, state, facts, where):
    """The product that each application is an instance of."""
    return (lambda key,item:{}), dict(products=products(state,facts))


def boxes(db, user, state, facts):
    found = products(state,facts)
    return dict(product=lambda key:found.get(key,""))


def machine_of(db, tenant, state, new):
    """(machine, software) of a program that somebody wants to record, if it was found on exactly one machine. Otherwise None."""
    if new["category"] not in state["class"] or FAMILY not in parents(state["class"],new["category"]):
        return None
    called = str(new["fields"].get("software") or new["name"]).casefold()
    there = [(r["machine"],r["software"]) for r in open_ones(db,tenant,state) if r["software"].casefold() == called]
    return there[0] if len(there) == 1 else None


def usable(state):
    """Every service that is in use. A person knows which one uses an application, also if nothing says so yet."""
    return {k for k,i in state["item"].items() if i["category"] in state["class"] and "Service" in parents(state["class"],i["category"]) and not retired(state,k)}


def choices(db, tenant):
    rows = db.execute("SELECT DISTINCT ON (machine,software) machine,software,left_out FROM app_choice WHERE tenant=%s ORDER BY machine,software,id DESC",(tenant,)).fetchall()
    return {(r["machine"],r["software"]) for r in rows if r["left_out"]}


def provides(state, software, services, decided):
    """The services this product is known for, such as a picture album for the photos. The list comes with the model."""
    own = starter.tokens(software)
    direct = [k for k,r in starter.SET.items() if own & set(r["signs"])]
    # One application can do the work of several services. Whoever records them one by one is right as well.
    hits = [(k,starter.SET[k]) for k in dict.fromkeys([*direct,*(c for k in direct for c in starter.SET[k].get("covers",[]))])]
    return {s for s in services for k,r in hits
            if decided.get(k) == s or starter.telling(r) & starter.tokens(state["item"][s]["name"])}


def typical(state, decided, key="", name="", purpose=""):
    """The usual service for a program: the one that is here already, or a new one to fill in, and those that a person may mean instead."""
    here = {k:state["item"][k] for k in usable(state)}
    row = starter.SET.get(key) or dict(name=name,purpose=purpose)
    item = starter.there(here,decided,key) if key else next((k for k,i in here.items() if i["name"].casefold() == name.casefold()),None)
    near = [k for k in (starter.nearby(here,decided,key) if key else ()) if k != item]
    return dict(key=key,name=row["name"],purpose=row["purpose"],kind=starter.CLASSES.get(key,SERVICES[0]),item=item or "",here=here[item]["name"] if item else "",
                near=[dict(item=k,name=here[k]["name"]) for k in near])


def installs(facts, software):
    """What the automation says about this machine: the role that installs it, "" if none does, None if it says nothing."""
    roles = [r for f in facts if f["attribute"] == "automation_roles" for r in str(f["value"]).split(", ")]
    own = starter.tokens(software)
    return next((r for r in roles if not starter.helper(r) and own & starter.tokens(r)),"") if roles else None


def passing(r):
    """Whether it was only heard for a short time, or not any more. Something that answers under a web name is there."""
    return bool(r.get("brief")) and not r["names"]


def without_ci(state, found, left_out=(), decided=None, facts=None):
    """Applications without a CI, with the services that could depend on them."""
    have, name = recorded(state), lambda k:state["item"][k]["name"]
    needs, on = edges(state,"depends-on"), edges(state,"runs-on")
    left = [s.casefold() for m,s in found if (m,s.casefold()) not in have and (m,s) not in left_out]
    placed = {s for s,_ in on}
    result = []
    for (machine,software),r in found.items():
        if (machine,software.casefold()) in have or (machine,software) in left_out or passing(r) or by_name(state,machine,r):
            continue
        # A service that already uses another application here may use this one too.
        here = {machine} | {k for k in programs(state) if (k,machine) in on}
        services = sorted({s for s,t in needs if t in here and "Service" in parents(state["class"],state["item"][s]["category"]) and not retired(state,s)},key=lambda k:(name(k).casefold(),k))
        use = (state["item"][machine].get("care") or {}).get("use") or next((HINT[w] for n in r["names"] if (w := n.split(".")[0]) in HINT),"")
        fits = provides(state,software,services,decided or {})
        # A single service is a clear answer only if nothing else runs on this machine.
        only = len(services) == 1 and not any((k,machine) in on for k in programs(state)) and sum(m == machine for m,_ in found) == 1
        # Recorded already, only nobody said where it runs. That is no question if it was found on one machine and there is one such CI.
        loose = [k for k in programs(state) if k not in placed and software_of(state,k) == software.casefold()]
        joins = loose[0] if len(loose) == 1 and left.count(software.casefold()) == 1 else ""
        # A program that is there already and says nothing else about its software, or is on this machine.
        there = [k for k in programs(state) if k in loose or software.casefold() in name(k).casefold() or (k,machine) in on and not state["item"][k]["fields"].get("software")]
        result.append(dict(joins=joins,machine=machine,machine_name=name(machine),software=software,versions=r["versions"],names=r["names"],source=r["source"],use=use,
                           services=[dict(item=s,name=name(s),chosen=s in fits or only and not fits) for s in services],
                           containers=r.get("containers",[]),heard=r.get("heard"),quiet=r.get("quiet",False),word=r.get("word",""),apart=r.get("apart",""),
                           # The containers of one application can have another name than the application. A person sees what is there.
                           beside=[] if fits else sorted({name(k) for k in programs(state) if (k,machine) in on} | {s for m,s in found if m == machine and s != software and found[m,s]["names"]},key=str.casefold),
                           installed_by=installs((facts or {}).get(machine,[]),software),
                           known=[dict(item=k,name=name(k)) for k in sorted(there,key=lambda k:(name(k).casefold(),k))]))
    return sorted(result,key=lambda r:(r["software"].casefold(),r["machine_name"].casefold(),r["machine"]))


def clear(state, rows):
    """Marks what can be saved in one list: no CI that could be meant already, and a name and a purpose that need no person."""
    taken = {i["name"].casefold() for k,i in state["item"].items() if not retired(state,k)}
    for r in rows:
        if r["joins"]:
            r.update(name=state["item"][r["joins"]]["name"],purpose=state["item"][r["joins"]]["reason"],clear=True,services=[dict(s,chosen=False) for s in r["services"]])
            continue
        many = sum(o["software"] == r["software"] for o in rows) > 1 or r["software"].casefold() in taken
        r["name"] = f"{r['software']} on {r['machine_name']}" if many else r["software"]
        uses = [s["name"] for s in r["services"] if s["chosen"]]
        r["purpose"] = "Provides "+" and ".join(uses) if uses else ""
        r["clear"] = bool(uses) and not r["known"] and r["name"].casefold() not in taken
    return rows


def open_ones(db, tenant, state):
    from core import dots
    found = running(db,tenant,state)
    if not found:
        return []
    decided = {k:r["item"] for k,r in starter.decisions(db,tenant).items() if r["item"]}
    return without_ci(state,found,choices(db,tenant),decided,dots.stored(db,tenant))


def waiting(db, tenant, state):
    """One task for all applications that run and have no CI."""
    if apps := open_ones(db,tenant,state):
        names = [f"{a['software']} on {a['machine_name']}" for a in apps]
        yield dict(key="applications",version=sha256(repr(names).encode()).hexdigest()[:16],title=", ".join(names[:3])+(f" and {len(names)-3} more" if len(names) > 3 else ""),
                   ask="You recorded it already. Only its machine is missing." if all(a["joins"] for a in apps) and len(apps) == 1 else "It runs there and has no CI yet. Say which service uses it." if len(apps) == 1 else "They run there, and no CI says so yet. Say which services use them.",
                   since=db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"],why="New records belong to nobody yet",weight=0,page="Applications")


def feed(db, tenant):
    """The version and the web addresses of the applications that have a CI, in the form of every other source. None if there is nothing to tell."""
    state = snapshot(db,tenant)
    have, found, rows = recorded(state), running(db,tenant,state), []

    def say(key, how, **fields):
        rows.append(dict(ref=f"app:{key}:{len(rows)}",item=key,how=how,source="application",external=key,name="",fields=fields))
    for (machine,software),r in found.items():
        each = by_name(state,machine,r)
        if len(each) > 1:
            for key,version in each.items():
                say(key,versions.CONTAINER,software=software,**({"version":version} if version else {}))
        elif key := next(iter(each),None) or have.get((machine,software.casefold())):
            if len(r["versions"]) == 1:
                say(key,r.get("told") or (versions.CONTAINER if not r["names"] else versions.TOLD),software=software,version=r["versions"][0].lstrip("vV"))
            if r["names"]:
                say(key,versions.TOLD,web_addresses=", ".join(sorted(r["names"])))
    # Other applications say nothing about themselves. If only one runs on a machine, the names that lead there are its own.
    # With several, nobody guesses: a person writes the address on the CI.
    mine, on = set(programs(state)), edges(state,"runs-on")
    known = public_names.known(db,tenant,state)
    for machine in sorted({m for k,m in on if k in mine}):
        there = {k for k,m in on if m == machine and k in mine}
        others = [w for m,w in found if m == machine and (m,w.casefold()) not in have]
        names = sorted(n for n,r in known.items() if r["answers"] and r["item"] == machine and not any(n in f["names"] for f in found.values()))
        if len(there) == 1 and not others and names:
            say(*there,"the only application on this machine",web_addresses=", ".join(names))
    if not rows and not current(db,tenant,APP)["enabled"]:
        return None
    return dict(provider=APP,connection="",title=SOURCE.manifest["name"],app=SimpleNamespace(manifest={"dots":{"application":"is"}},discover=lambda _:(rows,{})))


def refresh(connect, tenant, force=False):
    """Asks a name with an application once a day, and any other one once a week. A failure is noted, and the answer before it stays."""
    here, self = own()
    with connect() as db:
        on = current(db,tenant,APP)["enabled"]
        if not on and not here:
            return 0
        names = [n for n,r in public_names.known(db,tenant,snapshot(db,tenant)).items() if r["answers"] and (on or n == here)]
        good, last = answers(db,tenant)
        now = db.execute("SELECT now() AS at").fetchone()["at"]
    wait = lambda n:AGAIN if last[n]["problem"] else FRESH if last[n]["software"] else SELDOM
    due = [n for n in sorted(names,key=lambda n:(n in last,last[n]["recorded_at"] if n in last else now,n)) if n not in last or force or n == here and (last[n]["software"],last[n]["version"]) != self or now-last[n]["recorded_at"] > wait(n)][:MOST]
    changed = False
    for name in due:
        before, said, problem = good.get(name), ("",""), ""
        try:
            said = self if name == here else SOURCE.look(name,before["software"] if before else "")
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as exc:
            log.warning("Application not read: %s",type(exc).__name__)
            problem = "It did not answer."
        with connect() as db:
            db.execute("INSERT INTO app_answer(tenant,name,software,version,problem) VALUES (%s,%s,%s,%s,%s)",(tenant,name,*said,problem))
        changed |= not problem and (before is None or (before["software"],before["version"]) != said)
    if changed:
        from core import dots
        dots.later(connect,tenant)
    return len(due)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else 0


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class New(Strict):
    """A service that did not exist yet, because nobody wrote down what the machine is there for."""
    name: str = Field(min_length=1,max_length=255)
    purpose: str = Field(min_length=1,max_length=1000)
    kind: str = Field(max_length=40)
    # The entry of the list that it was proposed from. The next program of this kind is offered this service, whatever its name is.
    typical: str = Field(default="",max_length=20)


class Which(Strict):
    machine: str = Field(min_length=1,max_length=128)
    software: str = Field(min_length=1,max_length=120)


class Named(Strict):
    machine: str = Field(min_length=1,max_length=128)
    software: str = Field(min_length=1,max_length=120)
    # A CI that is there already, or the name and purpose of a new one.
    item: str = Field(default="",max_length=128)
    name: str = Field(default="",max_length=255)
    purpose: str = Field(default="",max_length=1000)
    services: list[str] = Field(default_factory=list,max_length=200)
    new_service: New | None = None
    use: str = Field(default="",max_length=40)
    articles: list[str] = Field(default_factory=list,max_length=100)


class Left(Strict):
    machine: str = Field(min_length=1,max_length=128)
    software: str = Field(min_length=1,max_length=120)
    left_out: bool


class One(Strict):
    machine: str = Field(min_length=1,max_length=128)
    software: str = Field(min_length=1,max_length=120)
    services: list[str] = Field(default_factory=list,max_length=200)
    articles: list[str] = Field(default_factory=list,max_length=100)


class Many(Strict):
    applications: list[One] = Field(min_length=1,max_length=200)


class Apart(Strict):
    machine: str = Field(min_length=1,max_length=128)
    word: str = Field(min_length=1,max_length=255)
    apart: bool


def because(software, row):
    """Where the suggestion comes from, as the reason of the new relationship."""
    if row.get("why"):
        return row["why"]
    return f"{software} answers at {row['names'][0]}, reported by {row['source']}" if row["names"] else f"The containers of {software} write their logs there, reported by {row['source']}"


def save(db, user, n, row=None):
    """The CI, the machine it runs on, the services that depend on it and the articles about it. All of it or nothing."""
    state = snapshot(db,user.tenant)
    start = state["revision"]
    row = row or next((r for r in open_ones(db,user.tenant,state) if (r["machine"],r["software"]) == (n.machine,n.software)),None)
    if not row or not set(n.services) <= {s["item"] for s in row["services"]} | usable(state):
        raise HTTPException(409,"This was decided meanwhile, or something changed. Look at it again.")
    if not set(n.articles) <= {a["article"] for a in texts.naming(db,user.tenant,n.software)}:
        raise HTTPException(409,"An article changed meanwhile. Look at it again.")
    if n.use and n.use not in care.USES:
        raise HTTPException(422,"Choose what it is used for from the list.")
    if n.new_service and n.new_service.kind not in SERVICES:
        raise HTTPException(422,"Choose a business service or a technical service.")
    if n.new_service and n.new_service.typical and n.new_service.typical not in starter.SET:
        raise HTTPException(422,"This service is not on the list. Look at it again.")
    if n.item:
        if n.item not in {k["item"] for k in row["known"]}:
            raise HTTPException(422,"Choose one of the CIs that are offered.")
        old = state["item"][n.item]
        body = dict(ref=n.item,name=old["name"],category=old["category"],place=old["place"],reason=old["reason"],fields=old["fields"]|dict(software=n.software))
    else:
        name = " ".join(n.name.split())
        if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
            raise HTTPException(409,f"There is a CI “{name}” already. Choose it from the list, or take another name.")
        body = dict(name=name,category=CLASS,reason=n.purpose,fields=dict(software=n.software))
    item = change(db,user,state,Change(revision=state["revision"],kind="item",**body),None)["ref"]
    state = snapshot(db,user.tenant)
    services = list(dict.fromkeys(n.services))
    if n.new_service:
        name = " ".join(n.new_service.name.split())
        if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
            raise HTTPException(409,f"There is a CI “{name}” already. Take another name for the new service.")
        services.append(change(db,user,state,Change(revision=state["revision"],kind="item",name=name,category=n.new_service.kind,reason=n.new_service.purpose),None)["ref"])
        state = snapshot(db,user.tenant)
        if n.new_service.typical:
            starter.settle(db,user,state,n.new_service.typical,services[-1],"added")
    wanted = [(item,"runs-on",n.machine)]+[(s,"depends-on",item) for s in services]
    for subject,kind,target in wanted:
        if (subject,target) not in edges(state,kind):
            change(db,user,state,Change(revision=state["revision"],kind="relation",subject=subject,target=target,name=kind,
                                        reason=because(n.software,row)),None)
    # The way to the machine leads through the application now, so the shortcut ends. Its history stays.
    for service in services:
        state = snapshot(db,user.tenant)
        if (service,n.machine) in edges(state,"depends-on"):
            change(db,user,state,Change(revision=state["revision"],kind="relation",action="undo",subject=service,target=n.machine,name="depends-on",
                                        reason=f"Depends on {n.software}, which runs on it"),None)
    fresh = [[str(a),item] for a in dict.fromkeys(n.articles) if not texts.linked(db,user.tenant,a,item)]
    for article in dict.fromkeys(n.articles):
        texts.attach(db,user,article,item,f"Linked to {n.software}, which the article names")
    if n.use and not n.item:
        state = snapshot(db,user.tenant)
        change(db,user,state,Change(revision=state["revision"],kind="item",action="care",ref=item,reason=n.purpose,care=Care(use=n.use)),None)
    from core import cards
    text = f"{state['item'][item]['name']} runs on {state['item'][n.machine]['name']} · saved."
    answer = cards.keep(db,user,"application:"+item,"1","accept",text,start,articles=fresh)
    return dict(item=item,services=len(services),articles=len(set(n.articles)),answers=[answer])


def register_applications(app, identity, connect):
    import purpose
    from logs import known as names_of_people
    from talk import ready
    from core.usage import Meter

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/applications.js")
    def script(user=Depends(identity)):
        return FileResponse("applications.js",media_type="text/javascript")

    @app.get("/inventory/applications")
    def show(user=Depends(identity)):
        """What waits for a decision, from the database. No application is asked."""
        with connect() as db:
            state, boss = snapshot(db,user.tenant), manager(user)
            name = lambda k:state["item"].get(k,{}).get("name","is gone")
            out = [dict(machine=m,machine_name=name(m),software=s) for m,s in sorted(choices(db,user.tenant))]
            # Names of websites that nobody decided about are for administrators, as everywhere.
            rows = clear(state,open_ones(db,user.tenant,state)) if boss else []
            decided, spoken = starter.decisions(db,user.tenant), names_of_people(db,user.tenant) if boss else None
            model = ready(db,user.tenant) if boss else None
            for r in rows:
                keys = purpose.SIGNS.get(purpose.sign_of(r["software"]),[])
                # Of several, the one that is here already. Otherwise its main work.
                usual = [typical(state,decided,k) for k in keys]
                r["typical"] = next((u for u in usual if u["item"]),usual[0]) if usual and not any(s["chosen"] for s in r["services"]) else None
                r["private"] = purpose.private(state,spoken,r["software"])
                r["articles"] = [dict(article=a["article"],title=a["title"],why=a["why"]) for a in texts.naming(db,user.tenant,r["software"])]
            lost = containers.running(db,user.tenant,state)[1] if boss else []
            have = recorded(state)
            brief = sorted((dict(software=s,machine_name=name(m),heard=r["heard"]) for (m,s),r in running(db,user.tenant,state).items() if passing(r) and (m,s.casefold()) not in have and (m,s) not in choices(db,user.tenant)),key=lambda r:(r["software"].casefold(),r["machine_name"])) if boss else []
            people = signins.known(db,user.tenant) if boss else {}
            where = public_names.known(db,user.tenant,state) if people else {}
            nowhere = sorted({r["name"] for n,r in people.items() if n not in where and n not in written(state)},key=str.casefold)
            return dict(ai=dict(model=model["settings"].get("model",""),question=purpose.question(["…"])) if model else None,on=current(db,user.tenant,APP)["enabled"],nowhere=nowhere,containers=containers.trouble(db,user.tenant),unknown=lost,brief=brief,applications=rows,left_out=out if boss else [],services=sorted((dict(item=k,name=name(k)) for k in usable(state)),key=lambda s:s["name"].casefold()) if boss else [],uses={k:v["label"] for k,v in care.USES.items()},manager=boss)

    @app.post("/inventory/applications")
    def accept(n:Named,user=Depends(administrator)):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            made = save(db,user,n)
        from core import dots
        dots.later(connect,user.tenant)
        return made

    @app.post("/inventory/applications/typical")
    def ask(w:Which,user=Depends(administrator)):
        """Asks the connected model what an unknown program is. It gets the name of the program and nothing about this place. Nothing is saved."""
        with connect() as db:
            state = snapshot(db,user.tenant)
            if not any((r["machine"],r["software"]) == (w.machine,w.software) for r in open_ones(db,user.tenant,state)):
                raise HTTPException(409,"This was decided meanwhile. Look at it again.")
            if purpose.private(state,names_of_people(db,user.tenant),w.software):
                raise HTTPException(422,"This word is part of a name here, so it is not sent. Say yourself what it is there for.")
            decided, model = starter.decisions(db,user.tenant), ready(db,user.tenant)
        if not model:
            raise HTTPException(409,"No language model is connected. Say yourself what it is there for.")
        meter = Meter(connect,user,"purpose")
        try:
            found = purpose.usable(textmodel.generate(model["settings"],purpose.question([w.software]),limit=900,meter=meter),[w.software])["products"]
        except (ValueError,TypeError,KeyError,IndexError,AttributeError,httpx.HTTPError):
            raise HTTPException(502,meter.explain("The model gave no useful answer. Say yourself what it is there for.")) from None
        p = found[0] if found else dict(service="",new="",purpose="")
        return dict(typical=typical(state,decided,p["service"],p["new"],p["purpose"]) if p["service"] or p["new"] and p["purpose"] else None,cost=meter.note)

    @app.post("/inventory/applications/several")
    def accept_several(m:Many,user=Depends(administrator)):
        """The ticked ones of the list, with exactly the services and articles that were shown. All of them or none."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            rows = {(r["machine"],r["software"]):r for r in clear(state,open_ones(db,user.tenant,state)) if r["clear"]}
            if len({(o.machine,o.software) for o in m.applications}) != len(m.applications):
                raise HTTPException(422,"Decide about each one once.")
            answers = []
            for o in m.applications:
                if not (row := rows.get((o.machine,o.software))) or set(o.services) != {s["item"] for s in row["services"] if s["chosen"]}:
                    raise HTTPException(409,"This was decided meanwhile, or something changed. Look at it again.")
                made = save(db,user,Named(machine=o.machine,software=o.software,item=row["joins"],name=row["name"],purpose=row["purpose"],services=o.services,articles=o.articles,use=row["use"]),row)
                answers += made["answers"]
        from core import dots
        dots.later(connect,user.tenant)
        return dict(saved=len(m.applications),answers=answers)

    @app.post("/inventory/applications/split")
    def apart(c:Apart,user=Depends(administrator)):
        """Containers with a similar name are applications of their own, or one after all."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            if not any(r["machine"] == c.machine and c.word == (r["word"] if c.apart else r["apart"]) and (len(r["containers"]) > 1 or not c.apart) for r in open_ones(db,user.tenant,state)):
                raise HTTPException(409,"This was decided meanwhile. Look at it again.")
            db.execute("INSERT INTO container_split(tenant,machine,word,apart,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,c.machine,c.word,c.apart,user.subject))
        return dict(done=True)

    @app.post("/inventory/applications/leave")
    def leave(l:Left,user=Depends(administrator)):
        """Not asked again, or asked again after all. The inventory does not change."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state, out = snapshot(db,user.tenant), choices(db,user.tenant)
            open_ = {(r["machine"],r["software"]) for r in without_ci(state,running(db,user.tenant,state),out)}
            if (l.machine,l.software) not in (open_ if l.left_out else out):
                raise HTTPException(409,"This was decided meanwhile. Look at it again.")
            db.execute("INSERT INTO app_choice(tenant,machine,software,left_out,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,l.machine,l.software,l.left_out,user.subject))
        return dict(done=True)
