"""Which software a machine has, by the roles that automation gives it.

A person says once what a role installs. Each machine with this role then gets the same suggestion, and a person
confirms it. A role says what should be there, not what is there. When a role goes away, that is a question."""
import re
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core.providers import AUTOMATED
from core.rights import manager
from core.inventory import Change, change, parents, retired, snapshot

CLASS = "Application instance"
CUT = re.compile(r" and \d+ more$")


def refuse(status, text):
    raise HTTPException(status,text)


def plain(text):
    return re.sub(r"[^a-z0-9]+"," ",text.casefold()).strip()


def guess(role):
    """A readable name from the name of a role. Only a first word for the form, a person changes it."""
    last = re.split(r"[./]",role)[-1]
    return re.sub(r"[_-]+"," ",last).strip().capitalize()


def given(state):
    """Machine to its roles, and whether the list is whole. Only accepted machines that are in use."""
    found = {}
    for ref,link in state["link"].items():
        source, item = state["source"].get(ref,{}), link.get("target","")
        if source.get("source") in AUTOMATED and item in state["item"] and not retired(state,item):
            text = str(source.get("raw",{}).get("automation_roles",""))
            roles, whole = found.get(item,(set(),True))
            found[item] = (roles | {r for r in CUT.sub("",text).split(", ") if r},whole and not CUT.search(text))
    return found


def meanings(db, tenant):
    return {r["role"]:r["software"] for r in db.execute("SELECT DISTINCT ON (role) role,software FROM role_software WHERE tenant=%s ORDER BY role,id DESC",(tenant,))}


def choices(db, tenant):
    return {(r["role"],r["host"]):r for r in db.execute("SELECT DISTINCT ON (role,host) * FROM role_choice WHERE tenant=%s ORDER BY role,host,id DESC",(tenant,))}


def fits(software, name):
    words = set(plain(software).split())
    return bool(words) and words <= set(plain(name).split())


def read(db, tenant, state):
    hosts, means, said = given(state), meanings(db,tenant), choices(db,tenant)
    items, on = state["item"], {}
    for e in state["relation"].values():
        if e["active"] and e["name"] == "runs-on" and "Software" in parents(state["class"],items[e["subject"]]["category"]):
            on.setdefault(e["target"],set()).add(e["subject"])
    roles, offers, gone = {}, [], []
    for host,(names,_) in hosts.items():
        for role in names:
            roles.setdefault(role,[]).append(items[host]["name"])
    # Two roles can install the same thing on one machine. It is one decision.
    done = {(host,plain(means.get(role,""))) for (role,host),c in said.items() if c["outcome"] == "not" or c["item"] in items and not retired(state,c["item"])}
    for host,(names,_) in hosts.items():
        for role in sorted(names):
            software, old = means.get(role,""), said.get((role,host))
            if not software or old and (old["outcome"] == "not" or old["item"] in items and not retired(state,old["item"])) or (host,plain(software)) in done:
                continue
            done.add((host,plain(software)))
            there = sorted((i for i in on.get(host,()) if fits(software,items[i]["name"])),key=lambda i:(items[i]["name"].casefold(),i))
            offers.append(dict(role=role,host=host,name=items[host]["name"],software=software,there=[dict(id=i,name=items[i]["name"]) for i in there],
                               add=f"{software} on {items[host]['name']}"))
    for (role,host),c in said.items():
        if c["outcome"] == "here" and host in hosts and hosts[host][1] and role not in hosts[host][0] and c["item"] in items and not retired(state,c["item"]):
            gone.append(dict(role=role,host=host,name=items[host]["name"],item=c["item"],software=items[c["item"]]["name"]))
    # What runs on each of its machines as a CI already needs no question.
    recorded = {r for r in roles if all(any(fits(guess(r),items[i]["name"]) and not retired(state,i) for i in on.get(host,())) for host,(names,_) in hosts.items() if r in names)}
    order = lambda r:(r["software"].casefold(),r["name"].casefold(),r["role"])
    return dict(roles=[dict(role=r,hosts=sorted(h,key=str.casefold),software=means.get(r),guess=guess(r),recorded=r in recorded) for r,h in sorted(roles.items(),key=lambda x:(x[0] in means,-len(x[1]),x[0]))],
                offers=sorted(offers,key=order),gone=sorted(gone,key=order),machines=len(hosts))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Meaning(Strict):
    role: str = Field(min_length=1,max_length=80)
    # Empty: it installs nothing worth recording.
    software: str = Field(max_length=80,pattern=r"^[^\x00-\x1f]*$")


class Meanings(Strict):
    roles: list[Meaning] = Field(min_length=1,max_length=200)


class One(Strict):
    role: str = Field(min_length=1,max_length=80)
    host: str = Field(min_length=1,max_length=128)
    outcome: Literal["add","link","not","stays"]
    item: str = Field(default="",max_length=128)


class Choices(Strict):
    choices: list[One] = Field(min_length=1,max_length=100)


def register_installed(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        return user

    @app.get("/installed.js")
    def script(user=Depends(identity)):
        return FileResponse("installed.js",media_type="text/javascript")

    @app.get("/inventory/installed")
    def show(user=Depends(administrator)):
        with connect() as db:
            return read(db,user.tenant,snapshot(db,user.tenant))

    @app.post("/inventory/installed/roles")
    def mean(m:Meanings,user=Depends(administrator)):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
            known = {r["role"]:r["software"] for r in read(db,user.tenant,snapshot(db,user.tenant))["roles"]}
            if len({r.role for r in m.roles}) != len(m.roles) or not {r.role for r in m.roles} <= set(known):
                refuse(409,"The roles changed meanwhile. Look again.")
            for r in m.roles:
                if known[r.role] != r.software:
                    db.execute("INSERT INTO role_software(tenant,role,software,actor) VALUES (%s,%s,%s,%s)",(user.tenant,r.role,r.software,user.subject))
        return dict(saved=len(m.roles))

    @app.post("/inventory/installed")
    def decide(c:Choices,user=Depends(administrator)):
        added = 0
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            now = read(db,user.tenant,state)
            offers, gone = ({(r["role"],r["host"]):r for r in now[k]} for k in ("offers","gone"))
            if len({(o.role,o.host) for o in c.choices}) != len(c.choices):
                refuse(422,"Decide about each one once.")
            for o in c.choices:
                row = (gone if o.outcome == "stays" else offers).get((o.role,o.host))
                if not row:
                    refuse(409,"This changed meanwhile. Look again.")
                item = ""
                if o.outcome == "link":
                    if o.item not in {t["id"] for t in row["there"]}:
                        refuse(422,"Choose software that runs on this machine.")
                    item = o.item
                elif o.outcome == "stays":
                    item = row["item"]
                elif o.outcome == "add":
                    why = f"Role {o.role} installs it"
                    item = change(db,user,state,Change(revision=state["revision"],kind="item",name=row["add"],category=CLASS,reason=why),None)["ref"]
                    state = snapshot(db,user.tenant)
                    change(db,user,state,Change(revision=state["revision"],kind="relation",subject=item,name="runs on",target=o.host,reason=why),None)
                    state = snapshot(db,user.tenant)
                    added += 1
                db.execute("INSERT INTO role_choice(tenant,role,host,outcome,item,actor) VALUES (%s,%s,%s,%s,%s,%s)",
                           (user.tenant,o.role,o.host,dict(add="here",link="here").get(o.outcome,o.outcome),item,user.subject))
        return dict(added=added)
