"""Until when the software on an item gets security updates, as a public list says. Every date names its source and its age.

What is not known is said as not known. A name is matched only if the list uses the very same one, or a person chose it."""
from datetime import date, timedelta
import logging
import os
import re

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.appstate import current, having
from core.rights import manager
from core.inventory import lifecycle, parents, resolve, snapshot
import versions

log = logging.getLogger("rooksaga.ends")
# The app that brings the public list.
APP, SOURCE = next(iter(having("dates.read").items()))
ALL = "*"
FRESH, AGAIN, SOON, YEAR = timedelta(days=7), timedelta(hours=6), 90, 365


def plain(name):
    return " ".join(re.findall(r"[a-z0-9+]+",name.casefold()))


def answers(db, tenant):
    """The last good answer for each product, and whether asking failed since."""
    good = {r["product"]:r for r in db.execute("SELECT DISTINCT ON (product) * FROM software_answer WHERE tenant=%s AND problem='' ORDER BY product,id DESC",(tenant,)).fetchall()}
    last = {r["product"]:r for r in db.execute("SELECT DISTINCT ON (product) * FROM software_answer WHERE tenant=%s ORDER BY product,id DESC",(tenant,)).fetchall()}
    return good, last


def matches(db, tenant):
    return {r["software"]:r["product"] for r in db.execute("SELECT DISTINCT ON (software) * FROM software_match WHERE tenant=%s ORDER BY software,id DESC",(tenant,)).fetchall()}


def product_of(software, chosen, listed):
    """Entry of the list, "" if a person said none, None if nobody knows."""
    key = plain(software)
    if key in chosen:
        return chosen[key]
    fits = {p["name"] for p in listed if key in {plain(n) for n in (p["name"],p["label"],*p["aliases"])}}
    return fits.pop() if len(fits) == 1 else None


def line_of(version, releases):
    """The version line this one belongs to: 8.4.1 is in 8.4 if the list has it, or else in 8."""
    number = re.search(r"\d+(?:\.\d+)*",version)
    parts = number.group().split(".") if number else []
    while parts:
        found = next((r for r in releases if r["name"].split(" ")[0] == ".".join(parts)),None)
        if found:
            return found
        parts.pop()
    return None


def installed(state):
    """What runs where. Both the name and the version must be known."""
    for key,item in state["item"].items():
        fields = {f:v["value"] for f,v in item["resolved"].items()} if "resolved" in item else item["fields"]
        if fields.get("software") and lifecycle(item) not in ("retired","archived"):
            yield key,str(fields["software"]),str(fields.get("version") or "")


def read(db, tenant, state):
    """Rows by item, or nothing if the app is off."""
    if not current(db,tenant,APP)["enabled"]:
        return []
    from core import dots
    # What an application says about itself today is newer than what somebody wrote down.
    # What the automation asks for only counts where nobody knows what is installed.
    told = {k:versions.of(rows) for k,rows in dots.stored(db,tenant).items()}
    good, last = answers(db,tenant)
    chosen, listed, today = matches(db,tenant), good[ALL]["body"] if ALL in good else [], db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    rows = []
    for key,software,version in installed(state):
        runs, should = told.get(key,(None,None))
        version, basis = (runs["value"],"running") if runs else (version,"recorded") if version else (should["value"],"planned") if should else ("","")
        product = product_of(software,chosen,listed)
        said = good.get(product) if product else None
        line = line_of(version,said["body"]["releases"]) if said and version else None
        ends = date.fromisoformat(line["ends"]) if line and line["ends"] else None
        ended = bool(line) and (ends <= today if ends else line["ended"] is True)
        rows.append(dict(item=key,name=state["item"][key]["name"],software=software,version=version,basis=basis,product=product,line=line["name"] if line else "",
            ends=ends,ended=ended,known=bool(line) and (bool(ends) or line["ended"] is not None),newest=line["newest"] if line else "",
            read_at=said["recorded_at"] if said else None,stale=bool(said) and last[product]["problem"] != "",
            days=(ends-today).days if ends else None,link=SOURCE.PAGE+product if product else ""))
    return sorted(rows,key=lambda r:(not r["ended"],r["ends"] or date.max,r["software"].casefold(),r["name"].casefold()))


def warnings(rows):
    """What a person should know on the page of an item, in the form of leaving.warnings."""
    found = {}
    for r in rows:
        what = f"{r['software']} {r['line']}"
        if r["ended"]:
            found[r["item"]] = [dict(level="gap",text=f"{what} gets no more security updates"+(f" since {r['ends']}" if r["ends"] else "")+f", says {SOURCE.LABEL}.")]
        elif r["days"] is not None and r["days"] <= YEAR:
            found[r["item"]] = [dict(level="gap" if r["days"] <= SOON else "note",text=f"{what} gets security updates until {r['ends']}, says {SOURCE.LABEL}.")]
        if r["basis"] == "planned" and r["item"] in found:
            found[r["item"]][0]["text"] += " That is the version the automation asks for. Nobody knows which one is installed."
    return found


def noted(db, tenant, state):
    """All that is worth knowing about the software of each item."""
    from core import dots
    found = warnings(read(db,tenant,state))
    for key,rows in versions.warnings(dots.stored(db,tenant)).items():
        found.setdefault(key,[]).extend(rows)
    return found


def refresh(connect, tenant, force=False):
    """Asks for what is in use and older than a week. A failure is noted, and the answer before it stays."""
    with connect() as db:
        if not current(db,tenant,APP)["enabled"]:
            return 0
        state = snapshot(db,tenant)
        resolve(state)
        names = {s for _,s,_ in installed(state)}
        good, last = answers(db,tenant)
        chosen, now = matches(db,tenant), db.execute("SELECT now() AS at").fetchone()["at"]

    def due(product):
        old = last.get(product)
        return not old or force or now-old["recorded_at"] > (AGAIN if old["problem"] else FRESH)

    def ask(product, work):
        body, problem = {}, ""
        try:
            body = work()
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as exc:
            log.warning("End dates not read: %s",type(exc).__name__)
            problem = "The list could not be read."
        with connect() as db:
            db.execute("INSERT INTO software_answer(tenant,product,body,problem) VALUES (%s,%s,%s,%s)",(tenant,product,Jsonb(body),problem))
        return None if problem else body
    if not names:
        return 0
    listed, asked = good[ALL]["body"] if ALL in good else [], 0
    if due(ALL):
        asked += 1
        listed = ask(ALL,SOURCE.products) or listed
    for product in sorted({p for p in (product_of(n,chosen,listed) for n in names) if p})[:50]:
        if due(product):
            asked += 1
            ask(product,lambda product=product:SOURCE.versions(product))
    return asked


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else 0


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    software: str = Field(min_length=1,max_length=200)
    # Empty: the list has nothing about it.
    product: str = Field(max_length=81)


def register_ends(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/ends.js")
    def script(user=Depends(identity)):
        return FileResponse("ends.js",media_type="text/javascript")

    @app.get("/inventory/ends")
    def show(user=Depends(identity)):
        from core.impact import impact
        with connect() as db:
            state = snapshot(db,user.tenant)
            resolve(state)
            rows, listed = read(db,user.tenant,state), answers(db,user.tenant)[0].get(ALL)
            for r in rows:
                near = [r["item"],*(a["item"] for a in impact(state,r["item"])["affected"])] if r["ended"] or r["days"] is not None and r["days"] <= YEAR else []
                r["services"] = [state["item"][k]["name"] for k in near if "Service" in parents(state["class"],state["item"][k]["category"])]
            return dict(on=current(db,user.tenant,APP)["enabled"],manager=manager(user),rows=rows,
                        products=[dict(name=p["name"],label=p["label"]) for p in listed["body"]] if listed and manager(user) else [])

    @app.post("/inventory/ends/refresh")
    def again(user=Depends(administrator)):
        return dict(asked=refresh(connect,user.tenant,force=True))

    @app.post("/inventory/ends/match")
    def choose(m:Match,user=Depends(administrator)):
        with connect() as db:
            listed = answers(db,user.tenant)[0].get(ALL)
            if m.product and m.product not in {p["name"] for p in (listed["body"] if listed else [])}:
                raise HTTPException(422,"Choose an entry of the list.")
            db.execute("INSERT INTO software_match(tenant,software,product,actor) VALUES (%s,%s,%s,%s)",(user.tenant,plain(m.software),m.product,user.subject))
        return dict(asked=refresh(connect,user.tenant))
