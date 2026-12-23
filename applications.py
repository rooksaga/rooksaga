"""Applications that answer behind a proxy. Each one becomes a CI of its own between the service and the machine.

A tool reports which name leads to which machine. The app says what answers there and in which version. Together that is a
suggestion, and a person decides. After that the version is a reported fact of the CI, read again every day."""
from datetime import timedelta
import logging
import os
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

import care
import mentions
import public_names
from apps import appversions
from integrations import current, manager
import websites
from inventory import Care, Change, change, parents, retired, snapshot

log = logging.getLogger("rooksaga.applications")
APP, FRESH, SELDOM, AGAIN = "appversions", timedelta(hours=23), timedelta(days=7), timedelta(hours=3)
# At most this many names in one step, so that nobody waits long for anything else.
MOST = 40
CLASS, FAMILY = "Software instance", "Software"
SERVICES = ("Business service","Technical service")
# The first part of a name often says what a copy is for. It is only filled in, a person decides.
HINT = {"dev":"development","development":"development","test":"test","staging":"test"}


def own():
    """Rooksaga itself: (its name, its software and version). It asks nobody, because it knows."""
    from mcp_server import origin
    version = os.getenv("BUILD_VERSION","")
    return websites.host(urlsplit(origin()).hostname), ("Rooksaga",version if appversions.VERSION.fullmatch(version) else "")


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
    return found


def programs(state):
    return [k for k,i in state["item"].items() if i["category"] in state["class"] and FAMILY in parents(state["class"],i["category"]) and not retired(state,k)]


def edges(state, name):
    return [(e["subject"],e["target"]) for e in state["relation"].values() if e["active"] and e["name"] == name]


def recorded(state):
    """(machine, software) to the CI that stands for it: a program with this software that runs on this machine."""
    on = edges(state,"runs-on")
    return {(m,str(state["item"][k]["fields"].get("software") or "").casefold()):k for k in programs(state) for s,m in on if s == k}


def choices(db, tenant):
    rows = db.execute("SELECT DISTINCT ON (machine,software) machine,software,left_out FROM app_choice WHERE tenant=%s ORDER BY machine,software,id DESC",(tenant,)).fetchall()
    return {(r["machine"],r["software"]) for r in rows if r["left_out"]}


def waiting(state, found, left_out=()):
    """Applications without a CI, with the services that could depend on them."""
    have, name = recorded(state), lambda k:state["item"][k]["name"]
    needs, on = edges(state,"depends-on"), edges(state,"runs-on")
    result = []
    for (machine,software),r in found.items():
        if (machine,software.casefold()) in have or (machine,software) in left_out:
            continue
        services = sorted({s for s,t in needs if t == machine and "Service" in parents(state["class"],state["item"][s]["category"]) and not retired(state,s)},key=lambda k:(name(k).casefold(),k))
        use = (state["item"][machine].get("care") or {}).get("use") or next((HINT[w] for n in r["names"] if (w := n.split(".")[0]) in HINT),"")
        # A program that is there already and says nothing else about its software, or is on this machine.
        there = [k for k in programs(state) if software.casefold() in name(k).casefold() or (k,machine) in on and not state["item"][k]["fields"].get("software")]
        result.append(dict(machine=machine,machine_name=name(machine),software=software,versions=r["versions"],names=r["names"],source=r["source"],use=use,
                           services=[dict(item=s,name=name(s),chosen=len(services) == 1) for s in services],
                           known=[dict(item=k,name=name(k)) for k in sorted(there,key=lambda k:(name(k).casefold(),k))]))
    return sorted(result,key=lambda r:(r["software"].casefold(),r["machine_name"].casefold(),r["machine"]))


def open_ones(db, tenant, state):
    return waiting(state,running(db,tenant,state),choices(db,tenant))


def feed(db, tenant):
    """The versions of the applications that have a CI, in the form of every other source. None if there is nothing to tell."""
    state = snapshot(db,tenant)
    have = recorded(state)
    rows = [dict(ref=f"app:{k}",item=k,how="told by the application",source="application",external=k,name="",fields=dict(software=software,version=r["versions"][0]))
            for (machine,software),r in running(db,tenant,state).items() if (k := have.get((machine,software.casefold()))) and len(r["versions"]) == 1]
    if not rows and not current(db,tenant,APP)["enabled"]:
        return None
    return dict(provider=APP,connection="",title=appversions.manifest["name"],app=SimpleNamespace(manifest={"dots":{"application":"is"}},discover=lambda _:(rows,{})))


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
            said = self if name == here else appversions.look(name,before["software"] if before else "")
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as exc:
            log.warning("Application not read: %s",type(exc).__name__)
            problem = "It did not answer."
        with connect() as db:
            db.execute("INSERT INTO app_answer(tenant,name,software,version,problem) VALUES (%s,%s,%s,%s,%s)",(tenant,name,*said,problem))
        changed |= not problem and (before is None or (before["software"],before["version"]) != said)
    if changed:
        import dots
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


def register_applications(app, identity, connect):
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
            rows = open_ones(db,user.tenant,state) if boss else []
            for r in rows:
                r["articles"] = [dict(article=a["article"],title=a["title"],why=a["why"]) for a in mentions.naming(db,user.tenant,r["software"])]
            return dict(on=current(db,user.tenant,APP)["enabled"],applications=rows,left_out=out if boss else [],uses={k:v["label"] for k,v in care.USES.items()},manager=boss)

    @app.post("/inventory/applications")
    def accept(n:Named,user=Depends(administrator)):
        """The CI, the machine it runs on, the services that depend on it and the articles about it. All of it or nothing."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            row = next((r for r in open_ones(db,user.tenant,state) if (r["machine"],r["software"]) == (n.machine,n.software)),None)
            if not row or not set(n.services) <= {s["item"] for s in row["services"]}:
                raise HTTPException(409,"This was decided meanwhile, or something changed. Look at it again.")
            if not set(n.articles) <= {a["article"] for a in mentions.naming(db,user.tenant,n.software)}:
                raise HTTPException(409,"An article changed meanwhile. Look at it again.")
            if n.use and n.use not in care.USES:
                raise HTTPException(422,"Choose what it is used for from the list.")
            if n.new_service and n.new_service.kind not in SERVICES:
                raise HTTPException(422,"Choose a business service or a technical service.")
            if n.item:
                if n.item not in {k["item"] for k in row["known"]}:
                    raise HTTPException(422,"Choose one of the CIs that are offered.")
                old = state["item"][n.item]
                body = dict(ref=n.item,name=old["name"],category=old["category"],place=old["place"],reason=old["reason"],fields=old["fields"]|dict(software=n.software))
            else:
                name = " ".join(n.name.split())
                if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
                    raise HTTPException(409,f"There is a CI “{name}” already. Choose it from the list, or take another name.")
                body = dict(name=name,category=CLASS,place=state["item"][n.machine]["place"] or "",reason=n.purpose,fields=dict(software=n.software))
            item = change(db,user,state,Change(revision=state["revision"],kind="item",**body),None)["ref"]
            state = snapshot(db,user.tenant)
            services = list(dict.fromkeys(n.services))
            if n.new_service:
                name = " ".join(n.new_service.name.split())
                if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
                    raise HTTPException(409,f"There is a CI “{name}” already. Take another name for the new service.")
                services.append(change(db,user,state,Change(revision=state["revision"],kind="item",name=name,category=n.new_service.kind,reason=n.new_service.purpose),None)["ref"])
                state = snapshot(db,user.tenant)
            wanted = [(item,"runs-on",n.machine)]+[(s,"depends-on",item) for s in services]
            for subject,kind,target in wanted:
                if (subject,target) not in edges(state,kind):
                    change(db,user,state,Change(revision=state["revision"],kind="relation",subject=subject,target=target,name=kind,
                                                reason=f"{n.software} answers at {row['names'][0]}, reported by {row['source']}"),None)
            for article in dict.fromkeys(n.articles):
                mentions.attach(db,user,article,item,f"Linked to {n.software}, which the article names")
            if n.use and not n.item:
                state = snapshot(db,user.tenant)
                change(db,user,state,Change(revision=state["revision"],kind="item",action="care",ref=item,reason=n.purpose,care=Care(use=n.use)),None)
        import dots
        dots.later(connect,user.tenant)
        return dict(item=item,services=len(services),articles=len(set(n.articles)))

    @app.post("/inventory/applications/leave")
    def leave(l:Left,user=Depends(administrator)):
        """Not asked again, or asked again after all. The inventory does not change."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state, out = snapshot(db,user.tenant), choices(db,user.tenant)
            open_ = {(r["machine"],r["software"]) for r in waiting(state,running(db,user.tenant,state),out)}
            if (l.machine,l.software) not in (open_ if l.left_out else out):
                raise HTTPException(409,"This was decided meanwhile. Look at it again.")
            db.execute("INSERT INTO app_choice(tenant,machine,software,left_out,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,l.machine,l.software,l.left_out,user.subject))
        return dict(done=True)
