"""Who may use a business service, and so who may be affected when it stops. ITIL calls it an entitlement.

There are two sources. An app of an access provider reads which groups an application lets in, if an administrator switched
that on. The decision was made there, so it counts here at once and nobody is asked. Where there is no sign-in, a person
writes it down on the page of the service.

Who may use something does not always use it, so nothing here says that somebody did. People from a sign-in are only counted."""
import logging
import os
import re
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import people
from impact import impact, spreads
from appstate import REGISTRY, current
from rights import full, manager
from inventory import parents, retired, snapshot, unused
from known_accounts import Switch, ask, chosen
from signins import door
from attributes import host

log = logging.getLogger("rooksaga.entitled")
ASKED = {}
MOST = 20
# Whoever did not sign in for so long is forgotten here.
KEPT_DAYS = 30
SERVICES = {"Business service","service-offering"}
# On the way from a service to its applications. What stands behind a technical service or another application serves that one, and not the people.
ONWARD = SERVICES | {"Delivery"}
SIGNED, HERE = "Everyone who can sign in", "Everyone here"
RULES = "Whoever the rules at the sign-in allow"
# The heading that makes an article the one that says what people get.
OFFER = re.compile(r"^## What you get\s*$",re.M)


def sources():
    """Apps that can name these groups. Each says so in its manifest."""
    return {k:a for k,a in REGISTRY.items() if "groups.read" in a.manifest.get("capabilities",())}


def wanted(db, tenant):
    """App and connection with its settings, where an administrator allowed it."""
    return [(k,a,n,c) for k,a in sources().items() if (now := current(db,tenant,k))["enabled"] and now["settings"].get("entitled")
            for n,c in a.connections().items() if not c.get("paused")]


def kept(rows):
    """What stays of an answer. Without a web address nobody could say which CI it is about. A group that is named like an address loses the part behind it."""
    return sorted((dict(host=host(r["host"]),name=r["name"],everyone=r["everyone"],groups=[people.shown(g) for g in r["groups"]],more=r["more"],people=r["people"])
                   for r in rows if r["host"]),key=lambda r:(r["host"],r["name"]))


def refresh(connect, tenant, force=False):
    """Once a day. A failure keeps the answer before it, unless that came from another address."""
    with connect() as db:
        due = wanted(db,tenant)
    for key,app,name,settings in due:
        if answer := ask(ASKED,(tenant,key,name),settings,lambda s:kept(app.entitled(s)),force):
            with connect() as db:
                db.execute("""INSERT INTO signin_group AS k (tenant,source,connection,door,apps,problem) VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (tenant,source,connection) DO UPDATE SET problem=excluded.problem,door=excluded.door,
                        apps=CASE WHEN excluded.problem='' OR k.door<>excluded.door THEN excluded.apps ELSE k.apps END,
                        recorded_at=CASE WHEN excluded.problem='' THEN now() ELSE k.recorded_at END""",(tenant,key,name,door(settings),Jsonb(answer[0]),answer[1]))


def tick(connect):
    if tenant := os.getenv("APP_STORE_TENANT"):
        refresh(connect,tenant)
        with connect() as db:
            db.execute("DELETE FROM signin_member WHERE tenant=%s AND recorded_at<now()-make_interval(days=>%s)",(tenant,KEPT_DAYS))


def belongs(connect, tenant, account, claim):
    """Called after the sign-in was decided. Of the groups that the provider sends, only those are kept that open an application here,
    and only the latest answer. It gives no right, and an error here never keeps anybody out."""
    try:
        with connect() as db:
            sent = {people.shown(g).casefold() for g in claim if isinstance(g,str)} if isinstance(claim,list) else set()
            kept = [g for g in named(db,tenant) if g.casefold() in sent] if sent else []
            if kept:
                db.execute("""INSERT INTO signin_member(tenant,account,groups) VALUES (%s,%s,%s)
                    ON CONFLICT (tenant,account) DO UPDATE SET groups=excluded.groups,recorded_at=now()""",(tenant,account,kept))
            else:
                db.execute("DELETE FROM signin_member WHERE tenant=%s AND account=%s",(tenant,account))
    except Exception as exc:
        log.warning("The groups of a sign-in were not kept: %s",type(exc).__name__)


def own_groups(db, tenant, account):
    """For this person alone. What is not read any more does not count any more either."""
    row = db.execute("SELECT groups FROM signin_member WHERE tenant=%s AND account=%s",(tenant,account)).fetchone()
    known = set(named(db,tenant)) if row else set()
    return [g for g in row["groups"] if g in known] if row else []


def readings(db, tenant):
    """The last answer of each connection that may still be read."""
    found = []
    for key,app,name,settings in wanted(db,tenant):
        row = db.execute("SELECT door,apps,problem,recorded_at FROM signin_group WHERE tenant=%s AND source=%s AND connection=%s",(tenant,key,name)).fetchone()
        if row and row["door"] == door(settings):
            found.append(dict(row,source=app.manifest["name"]))
    return found


def named(db, tenant):
    """The groups that the provider of the sign-in here named, so that nobody has to type one."""
    from known_accounts import home
    here = home() and door(dict(endpoint=home()))
    return sorted({g for r in readings(db,tenant) if here and r["door"] == here for a in r["apps"] for g in a["groups"]},key=str.casefold)


def written(db, tenant):
    """What people wrote down, by service. The connections of a group from before there was a place for it count until somebody does."""
    from shared_graph import latest, live, today
    found, day = {}, today(db)
    for r in latest(db,tenant).values():
        if r["type"] == "relationship" and r["name"] == "may use" and r["source"].startswith("directory:") and live(r,day):
            row = found.setdefault(r["target"].removeprefix("item:"),dict(id=0,everyone=False,parties=[],actor=r["actor"],recorded_at=r["verified"]))
            row["parties"].append(r["source"].removeprefix("directory:"))
    for r in db.execute("SELECT DISTINCT ON (item) id,item,everyone,parties,actor,recorded_at FROM may_use WHERE tenant=%s ORDER BY item,id DESC",(tenant,)):
        found[r["item"]] = dict(r,parties=[str(p) for p in r["parties"]])
    return found


class Who:
    """Everything that is known about it, for one state of the inventory."""
    def __init__(self, db, tenant, state):
        from articles import directory
        self.state, self.entries, self.said, self.read, self.asked = state, directory(db,tenant), written(db,tenant), {}, readings(db,tenant)
        if any(r["apps"] for r in self.asked):
            import applications
            mine = applications.addressed(db,tenant)
            for r in self.asked:
                for a in r["apps"]:
                    if a["host"] != r["door"] and (key := mine.get(a["host"])) in state["item"]:
                        self.read.setdefault(key,[]).append(dict(a,source=r["source"],at=r["recorded_at"]))

    def line(self, key):
        return set(parents(self.state["class"],self.state["item"][key]["category"]))

    def is_service(self, key):
        return key in self.state["item"] and bool(SERVICES & self.line(key)) and not retired(self.state,key)

    def programs(self, ref):
        """The applications that the people of this service meet, over confirmed relationships."""
        found, queue = [], [ref,*(k for k,i in self.state["item"].items() if i.get("service") == ref and not retired(self.state,k))]
        seen = set(queue)
        for key in queue:
            for e in self.state["relation"].values():
                to = e["target"]
                if e["active"] and e["subject"] == key and spreads(self.state,e) == "yes" and to not in seen and not retired(self.state,to) and not unused(self.state,to):
                    seen.add(to)
                    if to in self.read:
                        found.append(to)
                    elif ONWARD & self.line(to):
                        queue.append(to)
        return sorted(found,key=lambda k:self.state["item"][k]["name"].casefold())

    def of(self, ref):
        """What is known about one service, each part with where it comes from."""
        read = [dict(item=k,through=self.state["item"][k]["name"],**{n:r[n] for n in ("everyone","groups","more","people","source","at")}) for k in self.programs(ref) for r in self.read[k]]
        row = self.said.get(ref)
        groups = [dict(id=p,name=self.entries[p]["name"]) for p in (row["parties"] if row else ()) if self.entries.get(p,{}).get("active")]
        return dict(read=read,said=dict(everyone=row["everyone"],groups=groups,by=row["actor"],at=row["recorded_at"]) if row and (row["everyone"] or groups) else None,revision=row["id"] if row else 0)

    def names(self, ref):
        """The same in single names. Never the name of a person from a sign-in."""
        own, found = self.of(ref), []
        for r in own["read"]:
            some = r["groups"]+([f"{r['people']} {'person' if r['people'] == 1 else 'people'} directly"] if r["people"] else [])
            found += [SIGNED] if r["everyone"] else some or [RULES]
        if said := own["said"]:
            found += [HERE] if said["everyone"] else [g["name"] for g in said["groups"]]
        return list({n.casefold():n for n in reversed(found)}.values())[::-1]

    def reach(self, refs):
        """Who may be affected when these stop, and for which of the services nobody knows it."""
        found, unknown = {}, []
        for ref in sorted({k for k in refs if self.is_service(k)},key=lambda k:self.state["item"][k]["name"].casefold()):
            name, names = self.state["item"][ref]["name"], self.names(ref)
            for n in names:
                found.setdefault(n.casefold(),dict(name=n,services=[]))["services"].append(name)
            if not names:
                unknown.append(name)
        return dict(groups=sorted(found.values(),key=lambda g:g["name"].casefold()),unknown=unknown)

    def stops(self, *refs):
        """The same for whatever stops with these CIs."""
        return self.reach({k for ref in refs if ref in self.state["item"] and not unused(self.state,ref) for k in (ref,*(a["item"] for a in impact(self.state,ref,down=refs)["affected"]))})

    def mine(self, db, user):
        """The services that this person may use, as far as their groups are known here. It only puts them first and never hides the others."""
        from groups import latest_roles
        person = people.person_of(db,user)
        ids = {k for k,e in self.entries.items() if e["kind"] == "group" and e["active"] and person and str(person["id"]) in map(str,e["members"])}
        ids |= {str(g) for g in (latest_roles(db,user.tenant).get(user.subject) or {"groups":()})["groups"]}
        outside = {people.shown(e["external"]).casefold() for k,e in self.entries.items() if k in ids and e["external"]}
        outside |= {g.casefold() for g in own_groups(db,user.tenant,user.subject)}
        def fits(own):
            said = own["said"]
            return any(r["everyone"] or outside & {g.casefold() for g in r["groups"]} for r in own["read"]) or bool(said) and (said["everyone"] or any(g["id"] in ids for g in said["groups"]))
        return {k for k in self.state["item"] if self.is_service(k) and fits(self.of(k))}


def for_agent(who, ref):
    """For an assistant. The sentence keeps "may" from becoming "does"."""
    return dict(who=who.names(ref) or None,note="Who may use it, not who does. "+("Read from the sign-in or written down by a person." if who.names(ref) else "Nobody wrote it down yet."))


def keep(db, user, state, ref, everyone, groups, revision):
    """Saves the answer of a person, from the page or from a suggestion that they accepted. revision: the answer that they saw."""
    if everyone and groups:
        raise HTTPException(422,"Choose groups, or everyone.")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('may_use'))",(user.tenant,))
    who = Who(db,user.tenant,state)
    if not who.is_service(ref):
        raise HTTPException(422,"Choose a business service that is in use.")
    if who.of(ref)["revision"] != revision:
        raise HTTPException(409,"Somebody changed it meanwhile. Look at it again.")
    if any((e := who.entries.get(g)) is None or e["kind"] != "group" or not e["active"] for g in groups):
        raise HTTPException(422,"Choose active groups from the list.")
    db.execute("INSERT INTO may_use(tenant,item,everyone,parties,actor) VALUES (%s,%s,%s,%s::uuid[],%s)",(user.tenant,ref,everyone,groups,user.subject))


class Said(BaseModel):
    model_config = ConfigDict(extra="forbid")
    everyone: bool = False
    groups: list[UUID] = Field(default_factory=list,max_length=MOST)
    # The number of the answer that the person saw.
    revision: int = Field(ge=0)


def register_entitled(app, identity, connect):
    @app.get("/entitled.js")
    def script(user=Depends(identity)):
        return FileResponse("entitled.js",media_type="text/javascript")

    @app.get("/may-use/{ref}")
    def show(ref: str, user=Depends(identity)):
        from agent_read import published
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            who = Who(db,user.tenant,state)
            if not who.is_service(ref):
                return dict(own=None,**who.stops(ref))
            # Which articles a person can read is checked by the page, as everywhere.
            offers = [str(a["article"]) for a in published(db,user.tenant) if any(l["kind"] == "item" and l["ref"] == ref for l in a["links"]) and OFFER.search(a["markdown"])]
        choices = [dict(id=k,name=e["name"]) for k,e in who.entries.items() if e["kind"] == "group" and e["active"]] if manager(user) else []
        return dict(own=who.of(ref),offers=offers,manager=manager(user),problem=next((r["problem"] for r in who.asked if r["problem"]),"") if manager(user) else "",
                    choices=sorted(choices,key=lambda c:c["name"].casefold()),**who.stops(ref))

    @app.post("/may-use/{ref}")
    def write(ref: str, s: Said, user=Depends(identity)):
        """A person writes it down where no sign-in says it. An empty answer takes it back."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            keep(db,user,snapshot(db,user.tenant),ref,s.everyone,list(dict.fromkeys(map(str,s.groups))),s.revision)
        return {"message":"Saved."}

    for key in sources():
        def switch(c: Switch, key=key, user=Depends(identity)):
            if not full(user):
                raise HTTPException(403,"Administrator required")
            with connect() as db:
                chosen(db,user,key,"entitled",c)
                if not c.on:
                    db.execute("DELETE FROM signin_group WHERE tenant=%s AND source=%s",(user.tenant,key))
                    db.execute("DELETE FROM signin_member WHERE tenant=%s",(user.tenant,))
            if not c.on:
                return {"message":"Saved. The groups that were read are deleted here. What people wrote down stays."}
            refresh(connect,user.tenant,force=True)
            with connect() as db:
                rows = readings(db,user.tenant)
            if problem := next((r["problem"] for r in rows if r["problem"]),""):
                return {"message":"Saved, but it could not be read. "+problem}
            n = sum(len(r["apps"]) for r in rows)
            return {"message":f"Saved. Rooksaga knows whom {n} application{'' if n == 1 else 's'} let{'s' if n == 1 else ''} in. It stands on the business services that need them."}
        app.post(f"/apps/{key}/entitled",name=f"entitled_{key}")(switch)
