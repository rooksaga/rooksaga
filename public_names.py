"""Where the public names lead. A tool, such as a reverse proxy, knows which names it answers for. The public name service knows
where everybody else is sent. Together they show what neither shows alone: a name that is still public although nothing answers
for it any more, one that leads past the usual way, and one that nobody outside can find.

Only names that a tool reported or a person wrote on a CI are asked for, once a day. Nothing is guessed, and no record becomes a CI."""
from collections import Counter
from datetime import timedelta
from ipaddress import ip_address, ip_network
import logging
import os
from urllib.parse import urlsplit

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import dots
from core.appstate import current, having
from core.rights import manager
from core.inventory import lifecycle, snapshot
from core.attributes import host

log = logging.getLogger("rooksaga.public_names")
# The app that asks where a public name leads.
APP, SOURCE = next(iter(having("names.read").items()))
FRESH, AGAIN, MOST = timedelta(hours=23), timedelta(hours=3), 200
INSIDE = ("local","localdomain","lan","home","internal","intranet","corp","private","test","example","invalid","localhost","onion","arpa")

# Only a person inside gets to these, also if the public name service names them.
OWN = [ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","100.64.0.0/10","fc00::/7","fe80::/10")]


def reachable(address):
    """Whether somebody outside could get there."""
    try:
        a = ip_address(address)
    except ValueError:
        return True
    return not any(a.version == n.version and a in n for n in OWN)


def outside(name):
    """Whether this can be a name that the public name service may be asked about."""
    return bool(name) and "." in name and name.rsplit(".",1)[1] not in INSIDE and bool(SOURCE.NAME.fullmatch(name))


def right(db, tenant):
    """What a person called right: each name with the addresses it led to then. Another address asks again."""
    rows = db.execute("""SELECT DISTINCT ON (card) id,card,mark,answer FROM task_answer WHERE tenant=%s AND card LIKE 'name:%%' ORDER BY card,id DESC""",(tenant,)).fetchall()
    return {(r["card"][5:],r["mark"]):r["id"] for r in rows if r["answer"] == "accept"}


def mark(row):
    return row["what"]+" "+" ".join(sorted(row["to"]))


def known(db, tenant, state):
    """Every name a tool reported: for which CI, and whether the tool still answers for it."""
    found = {}
    for r in db.execute("""SELECT DISTINCT ON (item,source,value) item,source,value,state FROM ci_fact
            WHERE tenant=%s AND attribute='domains' ORDER BY item,source,value,id DESC""",(tenant,)).fetchall():
        for part in str(r["value"]).split(","):
            name = host(part)
            if not outside(name) or r["item"] not in state["item"]:
                continue
            row = found.setdefault(name,dict(name=name,item=r["item"],source=r["source"],answers=False))
            if r["state"] != "gone":
                row.update(item=r["item"],source=r["source"],answers=True)
    return found


def everywhere(db, tenant, state):
    """These, and the web addresses that a person wrote on a CI, such as the mailbox at a provider. No tool sees those, because they never pass it."""
    found = known(db,tenant,state)
    for key,item in state["item"].items():
        for part in str(item["fields"].get("web_addresses") or "").split(","):
            name = host(urlsplit(part.strip() if "://" in part else "//"+part.strip()).hostname)
            if outside(name):
                found.setdefault(name,dict(name=name,item=key,source="a person",answers=True))
    return found


def fronts(db, tenant):
    """The names with a content network in front, and the tools that can say so. Of any other tool it stays unknown."""
    rows = [r for r in db.execute("""SELECT DISTINCT ON (item,source,value) source,value,state FROM ci_fact
            WHERE tenant=%s AND attribute='cdn_domains' ORDER BY item,source,value,id DESC""",(tenant,)).fetchall()]
    return {host(str(r["value"])) for r in rows if r["state"] != "gone"}, {r["source"] for r in rows}


def inside(db, tenant, state):
    """Where the name service of the own network leads each name: the CIs, by ID. A name that is known only there is never asked for outside."""
    found = {}
    for r in db.execute("""SELECT DISTINCT ON (item,source,value) item,value,state FROM ci_fact
            WHERE tenant=%s AND attribute='local_names' ORDER BY item,source,value,id DESC""",(tenant,)).fetchall():
        if r["state"] != "gone" and r["item"] in state["item"]:
            found.setdefault(host(str(r["value"])),set()).add(r["item"])
    return found


def told(db, tenant, state):
    """The way of every name that a tool answers for, without asking anybody outside. cdn: yes, no, or nothing if no tool says so.
    to: the last public answer, or nothing if nobody asked."""
    (behind, able), within, (good, _) = fronts(db,tenant), inside(db,tenant,state), answers(db,tenant)
    return [dict(name=n,item=r["item"],item_name=state["item"][r["item"]]["name"],source=r["source"],cdn="yes" if n in behind else "no" if r["source"] in able else "",
                 inside=sorted(state["item"][k]["name"] for k in within.get(n,())),to=good[n]["body"]["to"] if n in good else None)
            for n,r in sorted(known(db,tenant,state).items()) if r["answers"] and lifecycle(state["item"][r["item"]]) not in ("retired","archived")]


def alone(ways):
    """The CIs whose names all lead past a content network, as a tool says. Where nobody can say it, nothing is left out."""
    seen = {}
    for w in ways:
        seen.setdefault(w["item"],set()).add(w["cdn"])
    return {k for k,v in seen.items() if v == {"no"}}


def through(opens, ways):
    """Of the addresses under which people open a CI those that a content network receives first."""
    behind = {w["name"] for w in ways if w["cdn"] == "yes"}
    name = lambda x:host(urlsplit(x if "://" in x else "//"+x).hostname)
    return {k:some for k,all_ in opens.items() if (some := [x for x in all_ if name(x) in behind])}


def ways(db, tenant, state, opens):
    """Which CIs people reach past a content network, and which addresses of each CI it receives first."""
    said = told(db,tenant,state)
    first = through(opens,said)
    return alone(said), dict(cdn=lambda key:first.get(key,[]))


def answers(db, tenant):
    """The last good answer for each name, and the last one of all."""
    good = {r["name"]:r for r in db.execute("SELECT DISTINCT ON (name) * FROM name_answer WHERE tenant=%s AND problem='' ORDER BY name,id DESC",(tenant,)).fetchall()}
    last = {r["name"]:r for r in db.execute("SELECT DISTINCT ON (name) * FROM name_answer WHERE tenant=%s ORDER BY name,id DESC",(tenant,)).fetchall()}
    return good, last


def read(db, tenant, state):
    """One row for each name, first those that somebody should look at. what: left, other, fine, inside, usual or unknown."""
    names = everywhere(db,tenant,state)
    good, last = answers(db,tenant)
    # The usual way in is the address that most names share. With less than three names there is no usual one.
    ways = Counter(a for n,r in names.items() if r["answers"] and n in good for a in good[n]["body"]["to"] if reachable(a))
    way, share = ways.most_common(1)[0] if ways else ("",0)
    usual = set()
    if share >= 3 and share*2 > sum(r["answers"] and n in good and any(map(reachable,good[n]["body"]["to"])) for n,r in names.items()):
        usual = {a for n,r in names.items() if r["answers"] and n in good and way in good[n]["body"]["to"] for a in good[n]["body"]["to"]}
    rows, agreed = [], right(db,tenant)
    for name,r in names.items():
        item, said = state["item"][r["item"]], good.get(name)
        over = lifecycle(item) in ("retired","archived")
        public = bool(said and said["body"]["to"])
        if said and not public and (over or not r["answers"]):
            continue        # Gone here and outside. Nothing is left of it.
        what = "unknown" if not said else "left" if public and (over or not r["answers"]) else "inside" if not any(map(reachable,said["body"]["to"])) else "other" if usual and not usual & set(said["body"]["to"]) else "usual"
        why = "" if what != "left" else f"{item['name']} is marked as {lifecycle(item)}." if over else f"{r['source']} no longer answers for it."
        rows.append(dict(name=name,what=what,why=why,item=r["item"],item_name=item["name"],source=r["source"],via=said["body"]["via"] if said else [],to=said["body"]["to"] if said else [],
                         read_at=said["recorded_at"] if said else None,stale=name in last and last[name]["problem"] != "",answer=None))
        if done := agreed.get((name,mark(rows[-1]))):
            rows[-1].update(what="fine",answer=done)
    order = ("left","other","unknown","inside","fine","usual")
    return sorted(rows,key=lambda r:(order.index(r["what"]),r["name"]))


def refresh(connect, tenant, force=False, find=everywhere, look=SOURCE.look, kind=""):
    """Asks for each name that is older than a day. A failure is noted, and the answer before it stays.
    find: which names. look: what is asked about each. kind: what stands before the name of another kind of answer."""
    with connect() as db:
        if not current(db,tenant,APP)["enabled"]:
            return 0
        names, (good, last) = [kind+n for n in find(db,tenant,snapshot(db,tenant))], answers(db,tenant)
        now = db.execute("SELECT now() AS at").fetchone()["at"]
    due = [n for n in sorted(names,key=lambda n:(n in last,last[n]["recorded_at"] if n in last else now,n))
           if n not in last or force or now-last[n]["recorded_at"] > (AGAIN if last[n]["problem"] else FRESH)][:MOST]
    lost = 0
    for asked,name in enumerate(due,1):
        body, problem = {}, ""
        try:
            body = look(name.removeprefix(kind))
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as exc:
            log.warning("Public name not read: %s",type(exc).__name__)
            problem, lost = "The public name service did not answer.", lost+1
        with connect() as db:
            # The same answer again only moves the time, so it is written once a day and no more.
            db.execute("INSERT INTO name_answer(tenant,name,body,problem) VALUES (%s,%s,%s,%s)",(tenant,name,Jsonb(body),problem))
        if lost >= 3:
            return asked        # It is not reachable now. The others are asked later.
    return len(due)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else 0


class Agreed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(max_length=255)
    # What the person saw.
    to: list[str] = Field(max_length=100)


def register_public_names(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/public_names.js")
    def script(user=Depends(identity)):
        return FileResponse("public_names.js",media_type="text/javascript")

    @app.get("/inventory/names")
    def show(user=Depends(administrator)):
        with connect() as db:
            on = current(db,user.tenant,APP)["enabled"]
            state = snapshot(db,user.tenant)
            return dict(on=on,rows=read(db,user.tenant,state) if on else [],names=told(db,user.tenant,state),
                        inside=[dict(name=n,items=[dict(id=k,name=state["item"][k]["name"]) for k in sorted(keys)]) for n,keys in sorted(inside(db,user.tenant,state).items())])

    @app.get("/inventory/names/loose")
    def without_a_ci(user=Depends(administrator)):
        """Names inside that lead to a machine nobody has recorded. The tools are asked now, so a person has to want it."""
        return dots.loose(connect,user.tenant,"local_names")

    @app.post("/inventory/names/right")
    def agree(a:Agreed,user=Depends(administrator)):
        """A person says that this name leads where it should. It is asked again only if it leads somewhere else."""
        from core import cards
        with connect() as db:
            state = snapshot(db,user.tenant)
            row = next((r for r in read(db,user.tenant,state) if r["name"] == a.name and r["what"] in ("other","left") and sorted(r["to"]) == sorted(a.to)),None)
            if not row:
                raise HTTPException(409,"This has changed. Look at it again.")
            said = f"“{a.name}” leads to {', '.join(row['to'])} on purpose."
            return dict(said=said,answers=[cards.keep(db,user,"name:"+a.name,mark(row),"accept",said,state["revision"])])

    @app.post("/inventory/names/refresh")
    def again(user=Depends(administrator)):
        return dict(asked=refresh(connect,user.tenant,force=True))
