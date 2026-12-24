"""What people sign in to with one account. An app of an access provider names the applications and their web addresses.

That tells two things: which applications nobody has described yet, and what stops letting people in if the sign-in fails.
Both are only suggested. Some applications have a sign-in of their own as well, so a person decides."""
from datetime import datetime, timedelta, timezone
import logging
import os
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
from psycopg.types.json import Jsonb

from integrations import current
from websites import host

log = logging.getLogger("rooksaga.signins")
FRESH, AGAIN = timedelta(hours=23), timedelta(hours=3)
# When each connection was asked last. After a restart it is asked again. The table only grows when something changed.
ASKED = {}


def sources():
    """Apps that can name what people sign in to. Each says so in its manifest."""
    from integrations import REGISTRY
    return {k:a for k,a in REGISTRY.items() if "signins.read" in a.manifest.get("capabilities",())}


def connected(db, tenant):
    return [(k,a,n,c) for k,a in sources().items() if current(db,tenant,k)["enabled"] for n,c in a.connections().items() if not c.get("paused")]


def door(settings):
    """The web address at which people sign in."""
    return host(urlsplit(settings["endpoint"]).hostname)


def last(db, tenant, source, connection, good=False):
    return db.execute("SELECT * FROM signin_reading WHERE tenant=%s AND source=%s AND connection=%s"+(" AND problem=''" if good else "")+" ORDER BY id DESC LIMIT 1",(tenant,source,connection)).fetchone()


def known(db, tenant):
    """Web address to the application that people sign in to there, from the last good answer. The sign-in itself is one of them."""
    found = {}
    for key,app,name,settings in connected(db,tenant):
        if (row := last(db,tenant,key,name,True)) and row["door"] == door(settings):
            here, title = row["door"], app.manifest["name"]
            for a in row["apps"]:
                if a["host"] and a["host"] != here:
                    found.setdefault(a["host"],dict(name=a["name"],door=here,source=title))
            found[here] = dict(name=title,door="",source=title)
    return found


def refresh(connect, tenant, force=False):
    """Once a day. A failure is noted, and the answer before it stays."""
    with connect() as db:
        due = [x for x in connected(db,tenant)]
    now, changed = datetime.now(timezone.utc), False
    for key,app,name,settings in due:
        at, failed = ASKED.get((tenant,key,name,settings["endpoint"]),(None,False))
        if at and not force and now-at < (AGAIN if failed else FRESH):
            continue
        apps, problem = [], ""
        try:
            apps = sorted({(host(a["host"]),a["name"]) for a in app.signins(settings) if a["name"]})
        except (httpx.HTTPError,OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError) as exc:
            # Only the kind of failure. A message can repeat an address.
            log.warning("Sign-ins not read: %s",type(exc).__name__)
            problem = "It did not answer."
        ASKED[tenant,key,name,settings["endpoint"]] = now, bool(problem)
        body = [dict(host=h,name=n) for h,n in apps]
        with connect() as db:
            before, good = last(db,tenant,key,name), last(db,tenant,key,name,True)
            same = before and before["problem"] == problem and (problem or before["apps"] == body and before["door"] == door(settings))
            if not same:
                db.execute("INSERT INTO signin_reading(tenant,source,connection,door,apps,problem) VALUES (%s,%s,%s,%s,%s,%s)",(tenant,key,name,door(settings),Jsonb(body),problem))
        changed |= not problem and (not good or good["apps"] != body or good["door"] != door(settings))
    if changed:
        import dots
        dots.later(connect,tenant)
    return len(due)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else 0


def feed(db, tenant):
    """For each application that has a CI: where people sign in to it, in the form of every other source. None if there is nothing to tell."""
    import applications
    people = {h:r for h,r in known(db,tenant).items() if r["door"]}
    if not people:
        return None
    mine = applications.addressed(db,tenant)
    rows = [dict(ref=f"signin:{h}",item=mine[h],how="same web address",source="signin",external=h,name="",fields=dict(signs_in_at=r["door"])) for h,r in sorted(people.items()) if h in mine]
    title = next(iter(people.values()))["source"]
    return dict(provider="signins",connection="",title=title,app=SimpleNamespace(manifest={"dots":{"signin":"is"}},discover=lambda _:(rows,{})))
